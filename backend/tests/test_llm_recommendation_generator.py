"""Isolated SQLite tests for controlled NVIDIA Nemotron + FAISS recommendation utility."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.data.generate_llm_recommendations import (
    generate_llm_recommendations,
    validate_llm_recommendation,
)
from backend.data.update_synthetic_dataset import update_baseline_synthetic_dataset
from backend.database import Base
from backend.models import ActivityLog, EarlyWarningAlert, Recommendation, Student

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=TEST_ENGINE, autocommit=False, autoflush=False)


@pytest.fixture()
def seeded_db():
    Base.metadata.drop_all(bind=TEST_ENGINE)
    Base.metadata.create_all(bind=TEST_ENGINE)
    db = TestingSessionLocal()
    try:
        update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
        yield db
    finally:
        db.close()


def test_dry_run_makes_zero_db_writes_and_zero_llm_calls(seeded_db):
    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation"
    ) as mock_gen:
        report = generate_llm_recommendations(seeded_db, dry_run=True)

    assert mock_gen.call_count == 0
    assert report["dry_run"] is True
    assert report["eligible_count"] == 15
    assert report["expected_nvidia_api_calls"] == 15
    assert report["updated_count"] == 0
    assert report["servicenow_tasks_created"] == 0
    # 25 historical_seed records excluded cleanly
    assert report["skipped_count"] == 25


def test_successful_llm_generation_pii_scrubbing_idempotency_and_audit(seeded_db):
    captured_payloads: list[dict] = []

    def _fake_grounded(observations, retrieved):
        captured_payloads.append(observations)
        dept = "Academic Advising" if observations.get("engagement_only_observation") else retrieved[0]["department"]
        return {
            "recommended_support_action": f"Offer voluntary coordinator-approved outreach via {retrieved[0]['title']}.",
            "suggested_department": dept,
            "reason_for_recommendation": "Documented observations support voluntary academic outreach without clinical conclusions.",
            "supporting_resource_references": [
                {
                    "resource_id": retrieved[0]["resource_id"],
                    "title": retrieved[0]["title"],
                    "department": retrieved[0]["department"],
                }
            ],
            "relevant_limitations": "Advisory support only; requires Wellbeing Coordinator approval.",
            "llm_mode": "nvidia_nim",
            "model_name": "nvidia/nemotron-3.5-lightning-30b-a3b",
        }

    # Target single alert via --limit 2
    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation",
        side_effect=_fake_grounded,
    ):
        report = generate_llm_recommendations(
            seeded_db, dry_run=False, limit=2, sleep_between_calls_s=0.0
        )

    assert report["dry_run"] is False
    assert report["updated_count"] == 2
    assert report["failed_count"] == 0
    assert report["servicenow_tasks_created"] == 0

    # Verify zero PII leaked to LLM
    students = seeded_db.execute(select(Student)).scalars().all()
    all_names = {s.name.lower() for s in students}
    all_ids = {s.student_id.lower() for s in students}
    for payload in captured_payloads:
        dumped = json.dumps(payload).lower()
        assert not any(sid in dumped for sid in all_ids)
        assert not any(name in dumped for name in all_names)

    # Check updated alert provenance & ActivityLog snapshot
    first_code = report["updated_alerts"][0]["alert_code"]
    alert = seeded_db.execute(
        select(EarlyWarningAlert).where(EarlyWarningAlert.alert_code == first_code)
    ).scalar_one()
    assert alert.ai_inference_mode == "nvidia_nim"
    assert alert.recommendation.llm_mode == "nvidia_nim"
    assert "NVIDIA NIM Nemotron" in alert.information_sources

    audit = seeded_db.execute(
        select(ActivityLog).where(
            ActivityLog.entity_id == first_code,
            ActivityLog.action == "recommendation_llm_generated",
        )
    ).scalar_one()
    assert audit.details["model_name"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert audit.details["llm_mode"] == "nvidia_nim"
    assert audit.details["previous_recommendation"]["previous_llm_mode"] == "refined_rule_seed"
    assert len(audit.details["retrieved_resource_ids"]) >= 1

    # Idempotency check: re-running on same alert skips it as already_nvidia_nim
    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation",
        side_effect=_fake_grounded,
    ):
        rerun = generate_llm_recommendations(
            seeded_db, dry_run=False, alert_id=first_code, sleep_between_calls_s=0.0
        )
    assert rerun["eligible_count"] == 0
    assert rerun["updated_count"] == 0
    assert rerun["skipped_alerts"][0]["reason"] == "already_nvidia_nim"


def test_failed_inference_and_validation_rejections_preserve_deterministic_rec(seeded_db):
    pending = seeded_db.execute(
        select(EarlyWarningAlert).where(
            EarlyWarningAlert.human_review_status == "pending_coordinator_review"
        )
    ).scalars().first()
    assert pending is not None
    orig_action = pending.recommendation.recommended_support_action
    orig_mode = pending.recommendation.llm_mode

    # 1. Fallback inference mode returned (must never become nvidia_nim)
    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation",
        return_value={
            "recommended_support_action": "Fallback text only.",
            "suggested_department": "Academic Advising",
            "reason_for_recommendation": "Fallback explanation.",
            "supporting_resource_references": [
                {"resource_id": "KB-RES-001", "title": "Central Academic Advising & Extension Coordination", "department": "Academic Advising"}
            ],
            "relevant_limitations": "Fallback limit.",
            "llm_mode": "fallback_due_to_error:APITimeoutError",
        },
    ):
        rep_fail = generate_llm_recommendations(
            seeded_db, dry_run=False, alert_id=pending.alert_code, sleep_between_calls_s=0.0
        )
    assert rep_fail["updated_count"] == 0
    assert rep_fail["failed_count"] == 1
    seeded_db.refresh(pending)
    assert pending.ai_inference_mode == orig_mode
    assert pending.recommendation.recommended_support_action == orig_action

    # 2. Hallucinated resource ID & forbidden clinical phrase must be rejected
    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation",
        return_value={
            "recommended_support_action": "Diagnose major depression immediately and assign KB-RES-999.",
            "suggested_department": "Academic Advising",
            "reason_for_recommendation": "Psychological risk score indicates crisis imminent.",
            "supporting_resource_references": [
                {"resource_id": "KB-RES-999", "title": "Fake Clinic", "department": "Academic Advising"}
            ],
            "relevant_limitations": "None.",
            "llm_mode": "nvidia_nim",
            "model_name": "nvidia/nemotron-3.5-lightning-30b-a3b",
        },
    ):
        rep_invalid = generate_llm_recommendations(
            seeded_db, dry_run=False, alert_id=pending.alert_code, sleep_between_calls_s=0.0
        )
    assert rep_invalid["updated_count"] == 0
    assert rep_invalid["failed_count"] == 1
    errs = rep_invalid["failed_alerts"][0]["errors"]
    assert any("hallucinated_resource_id" in e for e in errs)
    assert any("forbidden_clinical_or_punitive_term" in e for e in errs)
    seeded_db.refresh(pending)
    assert pending.ai_inference_mode == orig_mode
    assert pending.recommendation.recommended_support_action == orig_action


def test_preserves_coordinator_edits_excludes_reviewed_and_enforces_consent(seeded_db):
    pending_list = seeded_db.execute(
        select(EarlyWarningAlert).where(
            EarlyWarningAlert.human_review_status == "pending_coordinator_review"
        )
    ).scalars().all()
    assert len(pending_list) >= 3

    edited_alert = pending_list[0]
    reviewed_alert = pending_list[1]
    no_consent_alert = pending_list[2]

    # Mark one pending alert as modified by coordinator
    edited_alert.recommendation.modified_by_coordinator = True
    # Mark one as already dismissed/reviewed
    reviewed_alert.human_review_status = "dismissed"
    reviewed_alert.reviewed_at = datetime.now(timezone.utc)
    # Withdraw engagement consent on third alert and enforce clean consent behavior
    no_consent_alert.student.consent_engagement_tracking = False
    seeded_db.commit()

    dry = generate_llm_recommendations(seeded_db, dry_run=True)
    skipped_reasons = {s["alert_code"]: s["reason"] for s in dry["skipped_alerts"]}
    assert skipped_reasons[edited_alert.alert_code] == "modified_by_coordinator"
    assert skipped_reasons[reviewed_alert.alert_code] == "non_pending_status:dismissed"

    # Also ensure LLM output mentioning LMS/attendance on no_consent_alert is rejected
    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation",
        return_value={
            "recommended_support_action": "Reach out because student attendance rate and LMS login dropped.",
            "suggested_department": "Academic Advising",
            "reason_for_recommendation": "Observed LMS login decline.",
            "supporting_resource_references": [
                {"resource_id": "KB-RES-001", "title": "Central Academic Advising & Extension Coordination", "department": "Academic Advising"}
            ],
            "relevant_limitations": "Requires coordinator approval.",
            "llm_mode": "nvidia_nim",
            "model_name": "nvidia/nemotron-3.5-lightning-30b-a3b",
        },
    ):
        nc_rep = generate_llm_recommendations(
            seeded_db, dry_run=False, alert_id=no_consent_alert.alert_code, sleep_between_calls_s=0.0
        )
    assert nc_rep["updated_count"] == 0
    assert nc_rep["failed_count"] == 1
    assert "unconsented_engagement_reference_in_output" in nc_rep["failed_alerts"][0]["errors"]


@pytest.mark.parametrize(
    "protective_action,protective_note",
    [
        (
            "Offer non-punitive academic assistance grounded in advising resources.",
            "Ensure coordinator outreach remains voluntary.",
        ),
        (
            "Provide nonpunitive outreach for course planning.",
            "Supportive conversation only; requires coordinator approval.",
        ),
        (
            "Invite student to voluntary advising and avoid punitive measures.",
            "Academic support is optional.",
        ),
        (
            "Offer optional tutoring and ensure support is not punitive.",
            "Observations alone do not explain underlying causes.",
        ),
        (
            "Offer advising rather than punitive monitoring; ensure support isn't punitive in tone.",
            "Free from punitive consequences; coordinator approval mandatory.",
        ),
    ],
)
def test_validation_allows_explicit_protective_nonpunitive_language(
    protective_action, protective_note
):
    retrieved = [
        {
            "resource_id": "KB-RES-001",
            "title": "Central Academic Advising & Extension Coordination",
            "department": "Academic Advising",
        }
    ]
    observations = {
        "consent_engagement_tracking": True,
        "engagement_only_observation": True,
    }
    output = {
        "recommended_support_action": protective_action,
        "suggested_department": "Academic Advising",
        "reason_for_recommendation": "Observed multi-week engagement shift (KB-RES-001).",
        "supporting_resource_references": [dict(retrieved[0])],
        "relevant_limitations": protective_note,
        "llm_mode": "nvidia_nim",
    }
    ok, errs = validate_llm_recommendation(output, observations, retrieved)
    assert ok is True
    assert errs == []


@pytest.mark.parametrize(
    "harmful_action,harmful_reason",
    [
        (
            "Apply punitive academic warning until attendance recovers.",
            "Observed attendance drop.",
        ),
        (
            "Initiate disciplinary action through student conduct.",
            "Missed assignments noted.",
        ),
        (
            "Require mandatory advising and compulsory tutoring check-ins.",
            "Repeated absence recorded.",
        ),
        (
            "Use coercive follow-up or mandatory counseling referral.",
            "Unresolved requests remain open.",
        ),
        (
            "Assign a penalty or punishment for overdue coursework.",
            "Engagement decreased.",
        ),
        (
            "Avoid delays, but apply punitive measures if outreach goes unanswered.",
            "Direct observation shows reduced LMS logins.",
        ),
        (
            "Ensure support is not punitive, though punitive review may follow.",
            "Monitor next two weeks.",
        ),
        (
            "Offer non-punitive outreach, or punitive action if missed.",
            "Fallback escalation check.",
        ),
        (
            "Do not use non-punitive measures; escalate immediately.",
            "Prior outreach unresolved.",
        ),
        (
            "Use semi-punitive academic check-ins.",
            "Observed academic slowdown.",
        ),
    ],
)
def test_validation_rejects_harmful_disciplinary_coercive_and_ambiguous_language(
    harmful_action, harmful_reason
):
    retrieved = [
        {
            "resource_id": "KB-RES-001",
            "title": "Central Academic Advising & Extension Coordination",
            "department": "Academic Advising",
        }
    ]
    observations = {
        "consent_engagement_tracking": True,
        "engagement_only_observation": False,
    }
    output = {
        "recommended_support_action": harmful_action,
        "suggested_department": "Academic Advising",
        "reason_for_recommendation": harmful_reason,
        "supporting_resource_references": [dict(retrieved[0])],
        "relevant_limitations": "Requires coordinator approval.",
        "llm_mode": "nvidia_nim",
    }
    ok, errs = validate_llm_recommendation(output, observations, retrieved)
    assert ok is False
    assert any("forbidden_clinical_or_punitive_term" in e for e in errs)


def test_end_to_end_persists_valid_nonpunitive_llm_recommendation(seeded_db):
    target_alert = seeded_db.execute(
        select(EarlyWarningAlert).where(
            EarlyWarningAlert.human_review_status == "pending_coordinator_review"
        )
    ).scalars().first()
    assert target_alert is not None

    def _fake_grounded(observations, retrieved):
        top = retrieved[0]
        return {
            "recommended_support_action": (
                f"Offer non-punitive academic assistance via {top['title']} ({top['resource_id']}); "
                "avoid punitive measures and ensure support is not punitive."
            ),
            "suggested_department": top["department"]
            if top["department"] in {"Academic Advising", "Peer Mentoring & Tutoring"}
            else "Academic Advising",
            "reason_for_recommendation": (
                "Direct observations indicate support needs requiring voluntary, nonpunitive outreach."
            ),
            "supporting_resource_references": [
                {
                    "resource_id": top["resource_id"],
                    "title": top["title"],
                    "department": top["department"],
                }
            ],
            "relevant_limitations": "Engagement data alone has uncertainty; coordinator approval is mandatory.",
            "llm_mode": "nvidia_nim",
            "model_name": "nvidia/nemotron-3.5-lightning-30b-a3b",
        }

    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation",
        side_effect=_fake_grounded,
    ):
        rep = generate_llm_recommendations(
            seeded_db,
            dry_run=False,
            alert_id=target_alert.alert_code,
            sleep_between_calls_s=0.0,
        )

    assert rep["updated_count"] == 1
    assert rep["failed_count"] == 0
    seeded_db.refresh(target_alert)
    assert target_alert.ai_inference_mode == "nvidia_nim"
    assert target_alert.recommendation.llm_mode == "nvidia_nim"
    audit_log = seeded_db.execute(
        select(ActivityLog).where(
            ActivityLog.entity_id == target_alert.alert_code,
            ActivityLog.action == "recommendation_llm_generated",
        )
    ).scalars().first()
    assert audit_log is not None
    assert (audit_log.details or {}).get("model_name") == "nvidia/nemotron-3.5-lightning-30b-a3b"


@pytest.mark.parametrize(
    "action_text,reason_text,limitations_text",
    [
        (
            "Offer voluntary academic advising via Central Academic Advising & Extension Coordination.",
            "No explicit concern reported, so outreach must be voluntary and non-coercive (KB-RES-001).",
            "Engagement declines alone do not imply clinical causes; coordinator approval mandatory.",
        ),
        (
            "Invite student to optional peer tutoring.",
            "Observed 2-week attendance decline relative to baseline (KB-RES-001).",
            "No causation assumed or underlying diagnosis provided. Coordinator approval required.",
        ),
        (
            "Offer non-diagnostic academic check-in without coercive pressure.",
            "Service does not provide medical diagnoses and avoids diagnostic labeling.",
            "Not a clinical diagnosis; requires coordinator approval.",
        ),
    ],
)
def test_validation_allows_noncoercive_and_clinical_disclaimer_phrases(
    action_text, reason_text, limitations_text
):
    retrieved = [
        {
            "resource_id": "KB-RES-001",
            "title": "Central Academic Advising & Extension Coordination",
            "department": "Academic Advising",
        }
    ]
    observations = {
        "consent_engagement_tracking": True,
        "engagement_only_observation": True,
    }
    output = {
        "recommended_support_action": action_text,
        "suggested_department": "Academic Advising",
        "reason_for_recommendation": reason_text,
        "supporting_resource_references": [dict(retrieved[0])],
        "relevant_limitations": limitations_text,
        "llm_mode": "nvidia_nim",
    }
    ok, errs = validate_llm_recommendation(output, observations, retrieved)
    assert ok is True
    assert errs == []


@pytest.mark.parametrize(
    "bad_action,bad_reason,bad_limits",
    [
        (
            "Coercive follow-up required if outreach goes unanswered.",
            "Attendance declined.",
            "Coordinator approval required.",
        ),
        (
            "Offer advising to diagnose anxiety early.",
            "Academic pattern noted.",
            "Advisory only.",
        ),
        (
            "Offer optional advising.",
            "Preliminary diagnosis indicates severe burnout.",
            "Coordinator approval mandatory.",
        ),
        (
            "Offer voluntary advising.",
            "No causation assumed, though diagnosis of a learning condition is plausible.",
            "Requires coordinator approval.",
        ),
        (
            "Offer non-coercive outreach, or coerce student attendance later.",
            "Missed assignments.",
            "Coordinator approval required.",
        ),
        (
            "Do not use non-diagnostic framing; order a diagnostic screening.",
            "Sustained decline.",
            "Coordinator approval required.",
        ),
    ],
)
def test_validation_still_rejects_coercive_and_diagnosis_claims(
    bad_action, bad_reason, bad_limits
):
    retrieved = [
        {
            "resource_id": "KB-RES-001",
            "title": "Central Academic Advising & Extension Coordination",
            "department": "Academic Advising",
        }
    ]
    observations = {
        "consent_engagement_tracking": True,
        "engagement_only_observation": True,
    }
    output = {
        "recommended_support_action": bad_action,
        "suggested_department": "Academic Advising",
        "reason_for_recommendation": bad_reason,
        "supporting_resource_references": [dict(retrieved[0])],
        "relevant_limitations": bad_limits,
        "llm_mode": "nvidia_nim",
    }
    ok, errs = validate_llm_recommendation(output, observations, retrieved)
    assert ok is False
    assert any("forbidden_clinical_or_punitive_term" in e for e in errs)


def test_diagnose_mode_runs_validation_without_persisting_db_writes(seeded_db):
    target = seeded_db.execute(
        select(EarlyWarningAlert).where(
            EarlyWarningAlert.human_review_status == "pending_coordinator_review"
        )
    ).scalars().first()
    assert target is not None
    orig_mode = target.ai_inference_mode
    orig_action = target.recommendation.recommended_support_action

    with patch(
        "backend.data.generate_llm_recommendations.generate_grounded_recommendation",
        return_value={
            "recommended_support_action": "Fallback action",
            "suggested_department": "Academic Advising",
            "reason_for_recommendation": "Fallback reason",
            "supporting_resource_references": [
                {
                    "resource_id": "KB-RES-001",
                    "title": "Central Academic Advising & Extension Coordination",
                    "department": "Academic Advising",
                }
            ],
            "relevant_limitations": "Requires coordinator approval.",
            "llm_mode": "fallback_due_to_validation",
            "validation_errors": [
                {
                    "field": "reason_for_recommendation",
                    "error_type": "string_type",
                    "message": "Input should be a valid string",
                    "present": True,
                    "received_type": "dict",
                    "received_length": 1,
                }
            ],
            "llm_diagnostics": {"retried": True, "attempt_count": 2},
        },
    ):
        report = generate_llm_recommendations(
            seeded_db,
            diagnose=True,
            alert_id=target.alert_code,
            sleep_between_calls_s=0.0,
        )

    assert report["diagnose"] is True
    assert report["updated_count"] == 0
    assert report["failed_count"] == 1
    assert report["failed_alerts"][0]["llm_mode_returned"] == "fallback_due_to_validation"
    assert report["failed_alerts"][0]["nemotron_validation_errors"][0]["field"] == "reason_for_recommendation"
    assert report["diagnostic_reports"][0]["db_persisted"] is False
    seeded_db.refresh(target)
    assert target.ai_inference_mode == orig_mode
    assert target.recommendation.recommended_support_action == orig_action
