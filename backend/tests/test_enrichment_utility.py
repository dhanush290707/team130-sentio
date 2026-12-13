"""Isolated automated tests for the synthetic dataset enrichment utility."""

from __future__ import annotations

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.data.update_synthetic_dataset import update_baseline_synthetic_dataset
from backend.database import Base
from backend.models import EarlyWarningAlert, Student, SupportAction
from backend.services.seeding import seed_cohort_for_session


def _make_isolated_session():
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=eng)
    return sessionmaker(bind=eng, autocommit=False, autoflush=False)()


def test_enrichment_dry_run_is_readonly_and_targets_met():
    db = _make_isolated_session()
    try:
        report = update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=True)
        assert report["dry_run"] is True
        assert report["projected_students"] == 100
        assert report["students_to_insert"] == 100
        assert 15 <= report["projected_alerts"]["pending"] <= 20
        assert 8 <= report["support_actions"]["projected_active"] <= 10
        assert 15 <= report["support_actions"]["projected_completed"] <= 20
        assert report["support_actions"]["servicenow_task_ids_fabricated"] == 0

        # Dry-run must leave DB completely empty
        assert db.execute(select(func.count(Student.id))).scalar_one() == 0
        assert db.execute(select(func.count(EarlyWarningAlert.id))).scalar_one() == 0
        assert db.execute(select(func.count(SupportAction.id))).scalar_one() == 0
    finally:
        db.close()


def test_enrichment_apply_idempotency_and_academic_defaults():
    db = _make_isolated_session()
    try:
        first = update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
        assert first["dry_run"] is False
        assert db.execute(select(func.count(Student.id))).scalar_one() == 100

        pending_alerts = db.execute(
            select(EarlyWarningAlert).where(
                EarlyWarningAlert.human_review_status == "pending_coordinator_review"
            )
        ).scalars().all()
        assert 15 <= len(pending_alerts) <= 20

        # Engagement-only alerts must default to Academic Advising or Peer Mentoring, never mental health
        for al in pending_alerts:
            rule_ids = {r["rule_id"] for r in al.triggered_rules}
            if rule_ids == {"RULE_CONSENT_ENGAGEMENT_CHANGE"}:
                assert al.recommendation is not None
                assert al.recommendation.suggested_department in {
                    "Academic Advising",
                    "Peer Mentoring & Tutoring",
                }

        # Historical support actions must never fabricate ServiceNow task IDs
        actions = db.execute(select(SupportAction)).scalars().all()
        active_cnt = sum(1 for a in actions if a.status in {"Open", "In Progress", "Pending"})
        resolved_cnt = sum(1 for a in actions if a.status == "Resolved")
        assert 8 <= active_cnt <= 10
        assert 15 <= resolved_cnt <= 20
        assert all(a.mode == "historical_seed" and a.servicenow_task_id is None for a in actions)

        # Second run must be strictly idempotent (zero duplicates)
        second = update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
        assert second["students_to_insert"] == 0
        assert second["students_to_update"] == 0
        assert second["projected_alerts"]["new_pending_alerts"] == 0
        assert second["support_actions"]["new_active_historical"] == 0
        assert second["support_actions"]["new_completed_historical"] == 0
        assert db.execute(select(func.count(Student.id))).scalar_one() == 100
        assert db.execute(select(func.count(EarlyWarningAlert.id))).scalar_one() == len(
            db.execute(select(EarlyWarningAlert)).scalars().all()
        )
    finally:
        db.close()


def test_enrichment_preserves_reviewed_alerts_and_flags_outdated_pending():
    db = _make_isolated_session()
    try:
        seed_cohort_for_session(db, demo_session_id=None, num_students=16, seed=42)
        pending = db.execute(
            select(EarlyWarningAlert).where(
                EarlyWarningAlert.human_review_status == "pending_coordinator_review"
            )
        ).scalars().all()
        assert len(pending) >= 2

        # Mark one alert as coordinator-approved with custom notes
        reviewed_alert = pending[0]
        reviewed_alert.human_review_status = "approved"
        reviewed_alert.coordinator_notes = "Coordinator decision preserved."
        kept_pending = pending[1]
        db.commit()

        report = update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)
        assert 15 <= report["projected_alerts"]["pending"] <= 20
        assert len(report["outdated_pending_alerts_requiring_review"]) >= 1

        # Verify reviewed decision & kept pending alert were NOT overwritten
        db.expire_all()
        refreshed_reviewed = db.get(EarlyWarningAlert, reviewed_alert.id)
        refreshed_pending = db.get(EarlyWarningAlert, kept_pending.id)
        assert refreshed_reviewed.human_review_status == "approved"
        assert refreshed_reviewed.coordinator_notes == "Coordinator decision preserved."
        assert refreshed_pending.human_review_status == "pending_coordinator_review"
    finally:
        db.close()


def test_reconcile_legacy_alerts_dry_run_apply_preserve_and_idempotency():
    from backend.data.reconcile_legacy_alerts import reconcile_legacy_pending_alerts
    from backend.models import ActivityLog, Recommendation

    db = _make_isolated_session()
    try:
        # Enrich 100 students (15 valid pending alerts, 25 historical approved + support actions)
        update_baseline_synthetic_dataset(db, num_students=100, seed=42, dry_run=False)

        # Inject 2 legacy invalid pending alerts on normal/temporary_fluctuation students
        normal_stu = db.execute(
            select(Student).where(Student.scenario_category == "normal")
        ).scalars().first()
        fluct_stu = db.execute(
            select(Student).where(Student.scenario_category == "temporary_fluctuation")
        ).scalars().first()
        assert normal_stu is not None and fluct_stu is not None

        legacy_rules = [{"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE", "reason": "Legacy 1-week dip"}]
        legacy_obs = ["Legacy single-week observation"]
        a1 = EarlyWarningAlert(
            alert_code="ALT-LEG-001",
            student_pk=normal_stu.id,
            demo_session_id=None,
            alert_title="Legacy Alert 1",
            concise_summary="Legacy summary 1",
            operational_priority="low",
            human_review_status="pending_coordinator_review",
            triggered_rules=legacy_rules,
            supporting_observations=legacy_obs,
            ai_inference_mode="deterministic_seed",
        )
        a2 = EarlyWarningAlert(
            alert_code="ALT-LEG-002",
            student_pk=fluct_stu.id,
            demo_session_id=None,
            alert_title="Legacy Alert 2",
            concise_summary="Legacy summary 2",
            operational_priority="low",
            human_review_status="pending_coordinator_review",
            triggered_rules=legacy_rules,
            supporting_observations=legacy_obs,
            ai_inference_mode="deterministic_seed",
        )
        db.add_all([a1, a2])
        db.flush()
        db.add_all([
            Recommendation(
                alert_id=a1.id,
                recommended_support_action="Legacy action",
                suggested_department="Academic Advising",
                reason_for_recommendation="Legacy reason",
                supporting_resource_references=[],
                relevant_limitations="Legacy limit",
                llm_mode="deterministic_seed",
            ),
            Recommendation(
                alert_id=a2.id,
                recommended_support_action="Legacy action",
                suggested_department="Academic Advising",
                reason_for_recommendation="Legacy reason",
                supporting_resource_references=[],
                relevant_limitations="Legacy limit",
                llm_mode="deterministic_seed",
            ),
        ])
        db.commit()

        before_actions = db.execute(select(func.count(SupportAction.id))).scalar_one()

        # 1. Dry-run must identify only the 2 invalid alerts and leave DB unchanged
        dry = reconcile_legacy_pending_alerts(db, action="dismiss", dry_run=True)
        assert dry["dry_run"] is True
        assert dry["alerts_requiring_reconciliation"] == 2
        assert dry["valid_pending_alerts_unchanged"] == 15
        assert dry["dismissed_count"] == 0
        assert dry["servicenow_tasks_created"] == 0
        assert db.get(EarlyWarningAlert, a1.id).human_review_status == "pending_coordinator_review"

        # 2. Apply dismissal -> reconciles the 2 invalid alerts, preserves evidence & actions
        applied = reconcile_legacy_pending_alerts(
            db,
            action="dismiss",
            reason="Superseded after 8-week schedule update.",
            dry_run=False,
        )
        assert applied["dismissed_count"] == 2
        assert applied["valid_pending_alerts_unchanged"] == 15
        assert applied["servicenow_tasks_created"] == 0
        assert db.execute(select(func.count(SupportAction.id))).scalar_one() == before_actions

        db.expire_all()
        ref1 = db.get(EarlyWarningAlert, a1.id)
        assert ref1.human_review_status == "dismissed"
        assert ref1.triggered_rules == legacy_rules
        assert ref1.supporting_observations == legacy_obs
        assert "Superseded after 8-week schedule update." in (ref1.coordinator_notes or "")

        logs = db.execute(
            select(ActivityLog).where(ActivityLog.action == "legacy_alert_reconciled")
        ).scalars().all()
        assert len(logs) == 2

        # 3. Idempotency check
        second = reconcile_legacy_pending_alerts(db, action="dismiss", dry_run=False)
        assert second["alerts_requiring_reconciliation"] == 0
        assert second["dismissed_count"] == 0
    finally:
        db.close()


def test_reconcile_supersede_blocks_approval_and_skips_valid_rules():
    from backend.data.reconcile_legacy_alerts import reconcile_legacy_pending_alerts
    from backend.models import SupportRequest

    db = _make_isolated_session()
    try:
        seed_cohort_for_session(db, demo_session_id=None, num_students=6, seed=42)
        normal_stu = db.execute(
            select(Student).where(Student.scenario_category == "normal")
        ).scalars().first()
        fluct_stu = db.execute(
            select(Student).where(Student.scenario_category == "temporary_fluctuation")
        ).scalars().first()

        # Alert with NO valid remaining rules -> supersede allowed
        empty_alert = EarlyWarningAlert(
            alert_code="ALT-SUP-001",
            student_pk=normal_stu.id,
            demo_session_id=None,
            alert_title="Legacy Superseded Alert",
            concise_summary="Legacy summary",
            operational_priority="low",
            human_review_status="pending_coordinator_review",
            triggered_rules=[{"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE", "reason": "Legacy"}],
            supporting_observations=["Legacy obs"],
            ai_inference_mode="deterministic_seed",
        )
        # Student with a valid open support request -> supersede MUST skip
        db.add(
            SupportRequest(
                student_pk=fluct_stu.id,
                request_id="REQ-VALID-01",
                category="Financial Assistance",
                department="Financial Aid",
                status="open",
                days_waiting=15,
            )
        )
        partial_alert = EarlyWarningAlert(
            alert_code="ALT-SUP-SKIP",
            student_pk=fluct_stu.id,
            demo_session_id=None,
            alert_title="Partially Valid Legacy Alert",
            concise_summary="Legacy summary",
            operational_priority="low",
            human_review_status="pending_coordinator_review",
            triggered_rules=[{"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE", "reason": "Stale"}],
            supporting_observations=["Stale engagement drop"],
            ai_inference_mode="deterministic_seed",
        )
        db.add_all([empty_alert, partial_alert])
        db.commit()

        res = reconcile_legacy_pending_alerts(db, action="supersede", dry_run=False)
        assert res["superseded_count"] == 1
        assert len(res["skipped_valid_for_supersede"]) == 1
        db.expire_all()
        assert db.get(EarlyWarningAlert, empty_alert.id).human_review_status == "superseded"
        assert db.get(EarlyWarningAlert, partial_alert.id).human_review_status == "pending_coordinator_review"
    finally:
        db.close()


def test_reconcile_refresh_recomputes_evidence_preserves_audit_and_supersedes_empty():
    from backend.data.reconcile_legacy_alerts import reconcile_legacy_pending_alerts
    from backend.models import ActivityLog, Recommendation, SupportRequest

    db = _make_isolated_session()
    try:
        seed_cohort_for_session(db, demo_session_id=None, num_students=6, seed=42)
        normal_stu = db.execute(
            select(Student).where(Student.scenario_category == "normal")
        ).scalars().first()
        fluct_stu = db.execute(
            select(Student).where(Student.scenario_category == "temporary_fluctuation")
        ).scalars().first()

        # 1. Student with stale engagement rule PLUS valid open support request (15 days wait)
        db.add(
            SupportRequest(
                student_pk=normal_stu.id,
                request_id="REQ-OPEN-15D",
                category="Financial Assistance",
                department="Financial Aid",
                status="open",
                days_waiting=15,
            )
        )
        partial_alert = EarlyWarningAlert(
            alert_code="ALT-REF-001",
            student_pk=normal_stu.id,
            demo_session_id=None,
            alert_title="Legacy Partial Alert",
            concise_summary="Old engagement summary",
            operational_priority="low",
            human_review_status="pending_coordinator_review",
            triggered_rules=[
                {"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE", "reason": "Stale engagement"},
                {"rule_id": "RULE_UNRESOLVED_REQUESTS", "reason": "Old unresolved"},
            ],
            supporting_observations=["Stale engagement drop"],
            ai_inference_mode="deterministic_seed",
        )
        # 2. Student with NO valid remaining rules -> refresh should supersede
        empty_alert = EarlyWarningAlert(
            alert_code="ALT-REF-002",
            student_pk=fluct_stu.id,
            demo_session_id=None,
            alert_title="Legacy Empty Alert",
            concise_summary="Stale engagement only",
            operational_priority="low",
            human_review_status="pending_coordinator_review",
            triggered_rules=[
                {"rule_id": "RULE_CONSENT_ENGAGEMENT_CHANGE", "reason": "Stale engagement"},
            ],
            supporting_observations=["Stale engagement drop"],
            ai_inference_mode="deterministic_seed",
        )
        db.add_all([partial_alert, empty_alert])
        db.flush()
        db.add(
            Recommendation(
                alert_id=partial_alert.id,
                recommended_support_action="Old advising action",
                suggested_department="Academic Advising",
                reason_for_recommendation="Old reason",
                supporting_resource_references=[],
                relevant_limitations="Old limit",
                llm_mode="deterministic_seed",
            )
        )
        db.commit()

        res = reconcile_legacy_pending_alerts(db, action="refresh", dry_run=False)
        assert res["refreshed_count"] == 1
        assert res["superseded_count"] == 1
        assert res["servicenow_tasks_created"] == 0

        db.expire_all()
        refreshed = db.get(EarlyWarningAlert, partial_alert.id)
        superseded = db.get(EarlyWarningAlert, empty_alert.id)

        # Partial alert stays pending with recomputed valid rules (no stale engagement rule)
        assert refreshed.human_review_status == "pending_coordinator_review"
        refreshed_rule_ids = {r["rule_id"] for r in refreshed.triggered_rules}
        assert "RULE_CONSENT_ENGAGEMENT_CHANGE" not in refreshed_rule_ids
        assert {"RULE_UNRESOLVED_REQUESTS", "RULE_ASSISTANCE_DELAY"}.issubset(refreshed_rule_ids)
        assert refreshed.operational_priority == "high"
        assert refreshed.recommendation.suggested_department == "Financial Aid"

        # Original evidence preserved in ActivityLog
        audit = db.execute(
            select(ActivityLog).where(
                ActivityLog.entity_id == "ALT-REF-001",
                ActivityLog.action == "legacy_alert_refreshed",
            )
        ).scalar_one()
        assert len(audit.details["original_rules"]) == 2
        assert audit.details["original_priority"] == "low"

        # Empty alert superseded while preserving its original triggered_rules
        assert superseded.human_review_status == "superseded"
        assert superseded.triggered_rules[0]["rule_id"] == "RULE_CONSENT_ENGAGEMENT_CHANGE"

        # Re-running refresh is idempotent
        second = reconcile_legacy_pending_alerts(db, action="refresh", dry_run=False)
        assert second["alerts_requiring_reconciliation"] == 0
        assert second["refreshed_count"] == 0
        assert second["superseded_count"] == 0
    finally:
        db.close()
