"""Predefined synthetic demo scenarios for interactive evaluation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from backend.data.synthetic_generator import build_weekly_observations

_BASE_TIME = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)


def _ts(days_ago: int) -> str:
    return (_BASE_TIME - timedelta(days=days_ago)).isoformat()


def _eng(pattern: str, base_lms: int = 15, base_att: float = 0.90, consent: bool = True) -> dict[str, Any]:
    _, summary = build_weekly_observations(
        pattern=pattern,
        base_lms=base_lms,
        base_att=base_att,
        consent=consent,
        base_time=_BASE_TIME,
    )
    return summary


DEMO_SCENARIOS: dict[str, dict[str, Any]] = {
    "sustained_engagement_decline": {
        "scenario_id": "sustained_engagement_decline",
        "title": "Proactive: Sustained Engagement Decline (No Explicit Request)",
        "description": (
            "Synthetic student shows 3 consecutive weeks of declining LMS activity, "
            "attendance, and assignment completion relative to their 5-week baseline, "
            "without submitting a support request or reporting concerns."
        ),
        "student_data": {
            "student_id": "DEMO-STU-06",
            "name": "Priya Nair (Synthetic)",
            "department": "Mathematics",
            "year_of_study": "Year 2",
            "consent_engagement_tracking": True,
            "engagement_history": _eng("sustained_decline", base_lms=16, base_att=0.92),
            "voluntary_checkins": [],
            "support_requests": [],
            "unresolved_requests_count": 0,
            "max_days_waiting": 0,
            "previous_support_interactions": 0,
            "is_synthetic": True,
        },
    },
    "temporary_fluctuation": {
        "scenario_id": "temporary_fluctuation",
        "title": "Temporary Academic Fluctuation Followed by Recovery",
        "description": (
            "Synthetic student experienced a single-week dip in Week 7 followed by "
            "full recovery in Week 8; no coordinator outreach is warranted."
        ),
        "student_data": {
            "student_id": "DEMO-STU-07",
            "name": "Ethan Brown (Synthetic)",
            "department": "Business Administration",
            "year_of_study": "Year 2",
            "consent_engagement_tracking": True,
            "engagement_history": _eng("temporary_fluctuation", base_lms=16, base_att=0.90),
            "voluntary_checkins": [],
            "support_requests": [],
            "unresolved_requests_count": 0,
            "max_days_waiting": 0,
            "previous_support_interactions": 0,
            "is_synthetic": True,
        },
    },
    "repeated_requests": {
        "scenario_id": "repeated_requests",
        "title": "Repeated Academic Assistance Requests",
        "description": (
            "Synthetic student submitted three separate academic assistance requests "
            "over two weeks without receiving a coordinated response."
        ),
        "student_data": {
            "student_id": "DEMO-STU-01",
            "name": "Aarav Patel (Synthetic)",
            "department": "Computer Science",
            "year_of_study": "Year 2",
            "consent_engagement_tracking": True,
            "engagement_history": _eng("sustained_decline", base_lms=14, base_att=0.88),
            "voluntary_checkins": [
                {
                    "checkin_id": "DEMO-CHK-01",
                    "timestamp": _ts(1),
                    "feedback_text": (
                        "I have submitted three requests for help with Data Structures "
                        "and lab extensions over the last two weeks, but I still haven't "
                        "heard back from an advisor."
                    ),
                    "self_reported_academic_difficulties": [
                        "Data Structures coursework",
                        "missed lab deadlines",
                    ],
                    "explicit_assistance_requested": True,
                    "requested_assistance_type": "Academic Advising",
                }
            ],
            "support_requests": [
                {
                    "request_id": "DEMO-REQ-101",
                    "created_at": _ts(14),
                    "category": "Academic Advising",
                    "department": "Computer Science",
                    "status": "open",
                    "days_waiting": 14,
                    "resolved_at": None,
                },
                {
                    "request_id": "DEMO-REQ-102",
                    "created_at": _ts(8),
                    "category": "Peer Mentoring & Tutoring",
                    "department": "Computer Science",
                    "status": "open",
                    "days_waiting": 8,
                    "resolved_at": None,
                },
                {
                    "request_id": "DEMO-REQ-103",
                    "created_at": _ts(2),
                    "category": "Academic Advising",
                    "department": "Student Wellbeing",
                    "status": "open",
                    "days_waiting": 2,
                    "resolved_at": None,
                },
            ],
            "unresolved_requests_count": 3,
            "max_days_waiting": 14,
            "previous_support_interactions": 1,
            "is_synthetic": True,
        },
    },
    "unresolved_request": {
        "scenario_id": "unresolved_request",
        "title": "Long-Waiting Unresolved Support Request",
        "description": (
            "Synthetic student has an unresolved financial/academic support request "
            "waiting 19 days, reflecting the 3-week university appointment bottleneck."
        ),
        "student_data": {
            "student_id": "DEMO-STU-02",
            "name": "Maya Chen (Synthetic)",
            "department": "Nursing & Health Sciences",
            "year_of_study": "Year 3",
            "consent_engagement_tracking": True,
            "engagement_history": _eng("sustained_decline", base_lms=15, base_att=0.90),
            "voluntary_checkins": [
                {
                    "checkin_id": "DEMO-CHK-02",
                    "timestamp": _ts(2),
                    "feedback_text": (
                        "I applied for emergency bursary support almost three weeks ago "
                        "because my part-time hours were cut, and it is still pending. "
                        "I'm worried about affording textbooks for next month."
                    ),
                    "self_reported_academic_difficulties": ["textbook access", "clinical prep"],
                    "explicit_assistance_requested": True,
                    "requested_assistance_type": "Financial Assistance",
                }
            ],
            "support_requests": [
                {
                    "request_id": "DEMO-REQ-201",
                    "created_at": _ts(19),
                    "category": "Financial Assistance",
                    "department": "Financial Aid",
                    "status": "open",
                    "days_waiting": 19,
                    "resolved_at": None,
                }
            ],
            "unresolved_requests_count": 1,
            "max_days_waiting": 19,
            "previous_support_interactions": 0,
            "is_synthetic": True,
        },
    },
    "resource_access_difficulty": {
        "scenario_id": "resource_access_difficulty",
        "title": "Difficulty Accessing University Resources",
        "description": (
            "Synthetic student is bounced between fragmented departments while trying "
            "to arrange exam accommodations."
        ),
        "student_data": {
            "student_id": "DEMO-STU-03",
            "name": "Liam Williams (Synthetic)",
            "department": "Mechanical Engineering",
            "year_of_study": "Year 1",
            "consent_engagement_tracking": True,
            "engagement_history": _eng("stable", base_lms=13, base_att=0.86),
            "voluntary_checkins": [
                {
                    "checkin_id": "DEMO-CHK-03",
                    "timestamp": _ts(1),
                    "feedback_text": (
                        "I need help setting up quiet-room exam accommodations, but I was "
                        "told to email three different offices and still don't know where "
                        "to submit my documentation."
                    ),
                    "self_reported_academic_difficulties": ["exam accommodation setup"],
                    "explicit_assistance_requested": True,
                    "requested_assistance_type": "Accessibility Services",
                }
            ],
            "support_requests": [
                {
                    "request_id": "DEMO-REQ-301",
                    "created_at": _ts(10),
                    "category": "Accessibility Services",
                    "department": "Mechanical Engineering",
                    "status": "in_progress",
                    "days_waiting": 10,
                    "resolved_at": None,
                }
            ],
            "unresolved_requests_count": 1,
            "max_days_waiting": 10,
            "previous_support_interactions": 2,
            "is_synthetic": True,
        },
    },
    "academic_difficulties": {
        "scenario_id": "academic_difficulties",
        "title": "Explicitly Reported Academic Difficulties",
        "description": (
            "Synthetic student explicitly reports falling behind in quantitative "
            "modules alongside a consent-based sustained drop in LMS engagement."
        ),
        "student_data": {
            "student_id": "DEMO-STU-04",
            "name": "Sofia Garcia (Synthetic)",
            "department": "Economics",
            "year_of_study": "Year 2",
            "consent_engagement_tracking": True,
            "engagement_history": _eng("sustained_decline", base_lms=16, base_att=0.90),
            "voluntary_checkins": [
                {
                    "checkin_id": "DEMO-CHK-04",
                    "timestamp": _ts(0),
                    "feedback_text": (
                        "I am really struggling with Econometrics and Calculus II this term. "
                        "I've fallen behind on problem sets and would like peer tutoring "
                        "and study-plan help."
                    ),
                    "self_reported_academic_difficulties": [
                        "Econometrics problem sets",
                        "Calculus II concepts",
                    ],
                    "explicit_assistance_requested": True,
                    "requested_assistance_type": "Peer Mentoring & Tutoring",
                }
            ],
            "support_requests": [],
            "unresolved_requests_count": 0,
            "max_days_waiting": 0,
            "previous_support_interactions": 0,
            "is_synthetic": True,
        },
    },
    "normal": {
        "scenario_id": "normal",
        "title": "Normal Scenario (No Early Warning Necessary)",
        "description": (
            "Synthetic student with steady 8-week engagement, a resolved past request, "
            "and positive check-in feedback."
        ),
        "student_data": {
            "student_id": "DEMO-STU-05",
            "name": "Noah Kim (Synthetic)",
            "department": "Biological Sciences",
            "year_of_study": "Year 3",
            "consent_engagement_tracking": True,
            "engagement_history": _eng("stable", base_lms=16, base_att=0.92),
            "voluntary_checkins": [
                {
                    "checkin_id": "DEMO-CHK-05",
                    "timestamp": _ts(2),
                    "feedback_text": (
                        "Lab sessions are going well this week. My earlier advising "
                        "question was resolved and I feel on track for finals."
                    ),
                    "self_reported_academic_difficulties": [],
                    "explicit_assistance_requested": False,
                    "requested_assistance_type": None,
                }
            ],
            "support_requests": [
                {
                    "request_id": "DEMO-REQ-501",
                    "created_at": _ts(14),
                    "category": "Academic Advising",
                    "department": "Biological Sciences",
                    "status": "resolved",
                    "days_waiting": 2,
                    "resolved_at": _ts(12),
                }
            ],
            "unresolved_requests_count": 0,
            "max_days_waiting": 0,
            "previous_support_interactions": 1,
            "is_synthetic": True,
        },
    },
}


def list_demo_scenarios() -> list[dict[str, str]]:
    """Return metadata for all predefined interactive demo scenarios."""
    return [
        {
            "scenario_id": s["scenario_id"],
            "title": s["title"],
            "description": s["description"],
        }
        for s in DEMO_SCENARIOS.values()
    ]


def get_demo_scenario(scenario_id: str) -> dict[str, Any]:
    """Retrieve a predefined demo scenario by ID."""
    if scenario_id not in DEMO_SCENARIOS:
        valid = ", ".join(DEMO_SCENARIOS.keys())
        raise ValueError(f"Unknown scenario_id '{scenario_id}'. Valid options: {valid}")
    return DEMO_SCENARIOS[scenario_id]
