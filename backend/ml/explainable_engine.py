"""Explainable AI Early Warning Engine for Sentio (Track 02).

Combines transparent rule-based observations, NLP feedback analysis,
separate Isolation Forest demonstration signals, and RAG-grounded Nemotron
recommendations into a structured coordinator-review alert.
"""

from __future__ import annotations

from typing import Any

from backend.data.demo_scenarios import get_demo_scenario
from backend.integrations.nvidia.nemotron_client import summarize_feedback_and_observations
from backend.ml import detect_early_warnings
from backend.ml.historical_analysis import analyze_engagement_history
from backend.nlp.feedback_analyzer import analyze_feedback
from backend.rag.retriever import generate_recommendation


def _compute_operational_priority(student_data: dict[str, Any], triggered_rules: list[dict[str, Any]]) -> str:
    """Compute operational priority from explicit requests, unresolved needs, and wait time.

    Never uses psychological profiling or ML anomaly scores for prioritization.
    """
    if not triggered_rules:
        return "none"

    support_requests = student_data.get("support_requests") or []
    unresolved = [r for r in support_requests if r.get("status") in {"open", "in_progress"}]
    max_wait = max((int(r.get("days_waiting", 0)) for r in unresolved), default=0)
    checkins = student_data.get("voluntary_checkins") or []
    explicit_request = any(bool(c.get("explicit_assistance_requested")) for c in checkins)

    if max_wait >= 14 or len(unresolved) >= 2:
        return "high"
    if explicit_request or len(unresolved) >= 1 or max_wait >= 7:
        return "medium"
    return "low"


def _build_activity_timeline(student_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Build a chronological timeline of student-reported and operational events."""
    events: list[dict[str, Any]] = []
    for req in student_data.get("support_requests") or []:
        if req.get("created_at"):
            events.append(
                {
                    "timestamp": req["created_at"],
                    "source": "Support Request History",
                    "event": (
                        f"Support request {req.get('request_id')} ({req.get('category')}) "
                        f"created in {req.get('department')} — status: {req.get('status')}"
                    ),
                }
            )
    for chk in student_data.get("voluntary_checkins") or []:
        if chk.get("timestamp"):
            events.append(
                {
                    "timestamp": chk["timestamp"],
                    "source": "Voluntary Check-In",
                    "event": (
                        f"Check-in {chk.get('checkin_id')} submitted"
                        + (
                            f" (explicitly requested {chk.get('requested_assistance_type')})"
                            if chk.get("explicit_assistance_requested")
                            else ""
                        )
                    ),
                }
            )
    events.sort(key=lambda e: e["timestamp"])
    return events


def generate_explainable_alert(student_data: dict[str, Any]) -> dict[str, Any]:
    """Generate a structured, explainable early-warning alert for coordinator review.

    All alerts start with human_review_status='pending_coordinator_review'.
    The AI never auto-approves alerts or initiates ServiceNow actions.
    """
    if not isinstance(student_data, dict):
        raise ValueError("student_data must be a dictionary.")

    hybrid_result = detect_early_warnings(student_data)
    triggered_rules = hybrid_result["triggered_rules"]
    ml_demo = hybrid_result["ml_demonstration"]

    checkins = student_data.get("voluntary_checkins") or []
    latest_feedback = checkins[-1].get("feedback_text", "") if checkins else ""
    feedback_analysis = analyze_feedback(latest_feedback)
    historical_analysis = analyze_engagement_history(student_data)

    student_reported_facts = {
        "latest_feedback_text": feedback_analysis["cleaned_text"],
        "self_reported_academic_difficulties": [
            d
            for c in checkins
            for d in (c.get("self_reported_academic_difficulties") or [])
        ],
        "explicit_assistance_requested": any(
            bool(c.get("explicit_assistance_requested")) for c in checkins
        ),
        "requested_assistance_types": sorted(
            {
                c["requested_assistance_type"]
                for c in checkins
                if c.get("requested_assistance_type")
            }
            | set(feedback_analysis.get("requested_assistance", []))
        ),
        "contextual_sentiment": feedback_analysis["contextual_sentiment"],
        "historical_engagement_analysis": historical_analysis,
    }

    information_sources = ["Voluntary Student Check-Ins", "Support Request History"]
    if student_data.get("consent_engagement_tracking"):
        information_sources.append("Consent-Based Academic Engagement")

    timeline = _build_activity_timeline(student_data)
    operational_priority = _compute_operational_priority(student_data, triggered_rules)

    if not triggered_rules:
        return {
            "student_id": student_data.get("student_id", "UNKNOWN"),
            "alert_generated": False,
            "alert_title": "No Early Warning Required",
            "concise_summary": (
                "No support-delay, unresolved-request, or explicit-difficulty rules "
                "were triggered. Student appears on track."
            ),
            "operational_priority": "none",
            "human_review_status": "not_required",
            "triggered_rules": [],
            "supporting_observations": [],
            "relevant_activity_timeline": timeline,
            "information_sources": information_sources,
            "student_reported_facts": student_reported_facts,
            "rule_based_observations": [],
            "ml_demonstration_results": ml_demo,
            "ai_generated_recommendations": None,
            "recommended_assistance": None,
            "recommendation_limitations": None,
            "feedback_analysis": feedback_analysis,
        }

    # Build RAG + Nemotron recommendation and coordinator summary
    rag_observations = {
        "student_id": student_data.get("student_id"),
        "department": student_data.get("department"),
        "feedback_text": latest_feedback,
        "explicit_concerns": feedback_analysis.get("explicit_concerns", []),
        "requested_assistance": student_reported_facts["requested_assistance_types"],
        "self_reported_academic_difficulties": student_reported_facts[
            "self_reported_academic_difficulties"
        ],
        "supporting_observations": [
            obs for r in triggered_rules for obs in r.get("supporting_observations", [])
        ],
    }
    recommendation = generate_recommendation(rag_observations)
    summary_data = summarize_feedback_and_observations(
        feedback_text=latest_feedback,
        triggered_rules=triggered_rules,
        explicit_concerns=feedback_analysis.get("explicit_concerns", []),
    )

    information_sources.append("University Knowledge Base (FAISS RAG)")

    supporting_observations = [
        obs for r in triggered_rules for obs in r.get("supporting_observations", [])
    ]

    return {
        "student_id": student_data.get("student_id", "UNKNOWN"),
        "alert_generated": True,
        "alert_title": (
            f"Early Support Needed: {student_data.get('name', student_data.get('student_id'))} "
            f"({student_data.get('department', 'University')})"
        ),
        "concise_summary": summary_data["coordinator_summary"],
        "operational_priority": operational_priority,
        "human_review_status": "pending_coordinator_review",
        "triggered_rules": triggered_rules,
        "supporting_observations": supporting_observations,
        "relevant_activity_timeline": timeline,
        "information_sources": information_sources,
        "student_reported_facts": student_reported_facts,
        "rule_based_observations": triggered_rules,
        "ml_demonstration_results": ml_demo,
        "ai_generated_recommendations": {
            "summary_explanation": summary_data["supporting_observation_explanation"],
            "llm_mode": summary_data["llm_mode"],
            "recommendation": recommendation,
            "advisory_notice": (
                "AI-generated summary and recommendation are advisory only and require "
                "explicit Wellbeing Coordinator approval before initiating ServiceNow actions."
            ),
        },
        "recommended_assistance": {
            "recommended_support_action": recommendation["recommended_support_action"],
            "suggested_department": recommendation["suggested_department"],
            "reason_for_recommendation": recommendation["reason_for_recommendation"],
            "supporting_resource_references": recommendation[
                "supporting_resource_references"
            ],
        },
        "recommendation_limitations": recommendation["relevant_limitations"],
        "feedback_analysis": feedback_analysis,
    }


def run_demo_scenario(scenario_id: str) -> dict[str, Any]:
    """Execute the full Sentio AI/ML pipeline on a predefined demo scenario."""
    scenario = get_demo_scenario(scenario_id)
    student_data = scenario["student_data"]
    alert = generate_explainable_alert(student_data)

    ai_rec = (alert.get("ai_generated_recommendations") or {}).get("recommendation") or {}
    retrieved_resources = ai_rec.get("retrieved_resources", [])

    return {
        "scenario_id": scenario["scenario_id"],
        "scenario_title": scenario["title"],
        "scenario_description": scenario["description"],
        "input_observations": student_data,
        "triggered_rules": alert["triggered_rules"],
        "ml_demonstration_results": alert["ml_demonstration_results"],
        "feedback_analysis": alert["feedback_analysis"],
        "explainable_alert": alert if alert["alert_generated"] else None,
        "alert_generated": alert["alert_generated"],
        "retrieved_resources": retrieved_resources,
        "recommended_support_action": alert["recommended_assistance"],
    }
