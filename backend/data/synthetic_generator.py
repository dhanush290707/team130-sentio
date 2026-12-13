"""Reproducible synthetic student wellbeing & operational dataset generator.

Generates strictly synthetic student records for Track 02 (Early Warning System),
including 8-week chronological academic engagement histories.
No real student data is collected or processed.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

DEPARTMENTS = [
    "Computer Science",
    "Mechanical Engineering",
    "Business Administration",
    "Psychology",
    "Biological Sciences",
    "Mathematics",
    "Humanities",
    "Nursing & Health Sciences",
    "Architecture",
    "Law",
    "Economics",
    "Fine Arts",
]

YEARS_OF_STUDY = ["Year 1", "Year 2", "Year 3", "Year 4", "Graduate"]

FIRST_NAMES = [
    "Aarav", "Maya", "Liam", "Sofia", "Noah", "Priya", "Ethan", "Chloe",
    "Lucas", "Zara", "Oliver", "Ananya", "Mateo", "Elena", "Daniel", "Nadia",
    "Hannah", "Rohan", "Grace", "Leo",
]

LAST_NAMES = [
    "Patel", "Chen", "Williams", "Garcia", "Kim", "Nair", "Johnson", "Martinez",
    "Singh", "Brown", "Lee", "Rodriguez", "Sharma", "Davis", "Wilson", "Ali",
]

EMERGING_FEEDBACK_TEMPLATES = [
    (
        "I have been falling behind in my coursework and I'm not sure which office "
        "handles academic extensions. I submitted two requests already and haven't heard back.",
        ["coursework backlog", "unclear support navigation"],
        "Academic Advising",
    ),
    (
        "I'm struggling with my lab assignments and missed two lectures this week. "
        "Could someone connect me with peer tutoring or study skills support?",
        ["assignment difficulty", "missed lectures"],
        "Peer Mentoring & Tutoring",
    ),
    (
        "Financial stress from rent increases is making it hard to focus on midterms. "
        "I applied for emergency aid two weeks ago and the status is still pending.",
        ["financial stress affecting study", "midterm preparation"],
        "Financial Assistance",
    ),
    (
        "I need help setting up exam accommodations, but I was told to contact three "
        "different departments and still don't have an appointment.",
        ["accessibility accommodations", "fragmented department routing"],
        "Accessibility Services",
    ),
    (
        "Workload this semester feels overwhelming and I'm having trouble keeping up "
        "with deadlines. I would appreciate a check-in with an advisor.",
        ["workload management", "deadline pressure"],
        "Student Wellbeing",
    ),
]

NORMAL_FEEDBACK_TEMPLATES = [
    "Classes are going well this week. Looking forward to the group project.",
    "Had a helpful session with my academic advisor and feel back on track.",
    "Midterms were busy, but the library study group helped a lot.",
    "Everything is manageable right now. Thank you for checking in.",
]

RESOLVED_FEEDBACK_TEMPLATES = [
    "Thanks for following up—my tutoring schedule is set up and things are much clearer now.",
    "My extension request was approved last week and I've caught up on the module.",
]

SYNTHETIC_DIR = Path(__file__).resolve().parent / "synthetic"


def build_weekly_observations(
    pattern: str,
    base_lms: int = 15,
    base_att: float = 0.90,
    base_assign: float = 0.90,
    base_perf: float = 78.0,
    consent: bool = True,
    base_time: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build 8 chronological weekly observations plus backward-compatible summary scalars."""
    anchor = base_time or datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
    weeks: list[dict[str, Any]] = []

    for w_idx in range(8):
        # Chronological: oldest (7 weeks ago) -> newest (current week)
        week_dt = (anchor - timedelta(weeks=7 - w_idx)).date().isoformat()
        if not consent:
            weeks.append(
                {
                    "week_date": week_dt,
                    "attendance_rate": None,
                    "lms_activity": None,
                    "assignment_completion_rate": None,
                    "academic_performance": None,
                    "observation_available": False,
                    "consent_status": False,
                }
            )
            continue

        if pattern == "insufficient_history" and w_idx < 6:
            weeks.append(
                {
                    "week_date": week_dt,
                    "attendance_rate": None,
                    "lms_activity": None,
                    "assignment_completion_rate": None,
                    "academic_performance": None,
                    "observation_available": False,
                    "consent_status": True,
                }
            )
            continue

        if pattern == "missing_data" and w_idx in {1, 3, 5, 6}:
            weeks.append(
                {
                    "week_date": week_dt,
                    "attendance_rate": None,
                    "lms_activity": None,
                    "assignment_completion_rate": None,
                    "academic_performance": None,
                    "observation_available": False,
                    "consent_status": True,
                }
            )
            continue

        if pattern == "sustained_decline":
            if w_idx <= 4:
                lms = base_lms
                att = base_att
                assign = base_assign
                perf = base_perf
            elif w_idx == 5:
                lms = max(1, int(round(base_lms * 0.72)))
                att = round(max(0.35, base_att - 0.14), 2)
                assign = round(max(0.35, base_assign - 0.16), 2)
                perf = round(max(40.0, base_perf - 7.0), 1)
            elif w_idx == 6:
                lms = max(1, int(round(base_lms * 0.55)))
                att = round(max(0.30, base_att - 0.22), 2)
                assign = round(max(0.30, base_assign - 0.24), 2)
                perf = round(max(40.0, base_perf - 11.0), 1)
            else:
                lms = max(1, int(round(base_lms * 0.45)))
                att = round(max(0.30, base_att - 0.26), 2)
                assign = round(max(0.30, base_assign - 0.28), 2)
                perf = round(max(40.0, base_perf - 13.0), 1)
        elif pattern == "temporary_fluctuation":
            if w_idx == 6:  # One-week temporary dip followed by full recovery in week 7
                lms = max(1, int(round(base_lms * 0.50)))
                att = round(max(0.40, base_att - 0.25), 2)
                assign = round(max(0.40, base_assign - 0.22), 2)
                perf = round(max(45.0, base_perf - 8.0), 1)
            else:
                lms = base_lms
                att = base_att
                assign = base_assign
                perf = base_perf
        else:  # stable
            lms = base_lms
            att = base_att
            assign = base_assign
            perf = base_perf

        weeks.append(
            {
                "week_date": week_dt,
                "attendance_rate": round(float(att), 2),
                "lms_activity": int(lms),
                "assignment_completion_rate": round(float(assign), 2),
                "academic_performance": round(float(perf), 1),
                "observation_available": True,
                "consent_status": True,
            }
        )

    if not consent:
        summary = {
            "lms_logins_current_week": None,
            "lms_logins_4wk_avg": None,
            "attendance_rate_current": None,
            "attendance_rate_4wk_avg": None,
            "engagement_drop_pct": None,
            "weekly_observations": weeks,
        }
        return weeks, summary

    avail = [w for w in weeks if w["observation_available"]]
    curr_w = avail[-1] if avail else None
    early = avail[: max(1, len(avail) - 2)]
    avg_lms = round(sum(w["lms_activity"] for w in early) / len(early)) if early else None
    avg_att = round(sum(w["attendance_rate"] for w in early) / len(early), 2) if early else None
    curr_lms = curr_w["lms_activity"] if curr_w else None
    curr_att = curr_w["attendance_rate"] if curr_w else None
    drop_pct = (
        round(max(0.0, (avg_lms - curr_lms) / max(avg_lms, 1) * 100.0), 1)
        if (avg_lms is not None and curr_lms is not None)
        else None
    )

    summary = {
        "lms_logins_current_week": curr_lms,
        "lms_logins_4wk_avg": avg_lms,
        "attendance_rate_current": curr_att,
        "attendance_rate_4wk_avg": avg_att,
        "engagement_drop_pct": drop_pct,
        "weekly_observations": weeks,
    }
    return weeks, summary


def generate_synthetic_dataset(
    num_students: int = 100,
    seed: int = 42,
    save_to_disk: bool = True,
) -> dict[str, Any]:
    """Generate a reproducible synthetic dataset of university students.

    Args:
        num_students: Number of synthetic student records to generate.
        seed: Random seed for reproducibility.
        save_to_disk: If True, writes JSON and flattened CSV to backend/data/synthetic/.

    Returns:
        Dictionary containing synthetic student records, operational summary, and metadata.
    """
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    base_time = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)

    students: list[dict[str, Any]] = []
    flat_rows: list[dict[str, Any]] = []

    # Deterministic balanced schedule across 100 slots (works proportionally for any N)
    # 25% normal, 12% temporary_fluctuation, 8% insufficient_history, 8% missing_data,
    # 7% no_consent, 10% proactive_engagement_decline, 8% emerging_support_need,
    # 8% active_support_history, 14% resolved_support_request (plus extra resolved if needed)
    category_cycle = (
        ["normal"] * 25
        + ["temporary_fluctuation"] * 12
        + ["insufficient_history"] * 8
        + ["missing_data"] * 8
        + ["no_consent"] * 7
        + ["proactive_engagement_decline"] * 8
        + ["emerging_support_need"] * 7
        + ["active_support_history"] * 9
        + ["resolved_support_request"] * 16
    )

    for idx in range(num_students):
        student_id = f"STU-{1001 + idx}"
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        department = DEPARTMENTS[idx % len(DEPARTMENTS)]
        year_of_study = rng.choice(YEARS_OF_STUDY)

        # Ensure small N (e.g., 16 or 30) still includes all core categories deterministically
        if num_students < 100:
            small_cycle = [
                "normal",
                "emerging_support_need",
                "resolved_support_request",
                "proactive_engagement_decline",
                "temporary_fluctuation",
                "normal",
                "active_support_history",
                "insufficient_history",
                "missing_data",
                "no_consent",
            ]
            scenario_category = small_cycle[idx % len(small_cycle)]
        else:
            scenario_category = category_cycle[idx % len(category_cycle)]

        consent_tracking = scenario_category != "no_consent"
        base_lms = int(np_rng.integers(12, 21))
        base_att = round(float(np_rng.uniform(0.84, 0.96)), 2)
        base_assign = round(float(np_rng.uniform(0.84, 0.96)), 2)
        base_perf = round(float(np_rng.uniform(72.0, 88.0)), 1)

        if scenario_category == "normal":
            _, eng_history = build_weekly_observations(
                "stable", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text = rng.choice(NORMAL_FEEDBACK_TEMPLATES)
            difficulties: list[str] = []
            explicit_assist = False
            assist_type = None
            support_requests = []
            prev_interactions = int(np_rng.integers(0, 2))
        elif scenario_category == "temporary_fluctuation":
            _, eng_history = build_weekly_observations(
                "temporary_fluctuation", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text = rng.choice(NORMAL_FEEDBACK_TEMPLATES)
            difficulties = []
            explicit_assist = False
            assist_type = None
            support_requests = []
            prev_interactions = 0
        elif scenario_category == "insufficient_history":
            _, eng_history = build_weekly_observations(
                "insufficient_history", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text = ""
            difficulties = []
            explicit_assist = False
            assist_type = None
            support_requests = []
            prev_interactions = 0
        elif scenario_category == "missing_data":
            _, eng_history = build_weekly_observations(
                "missing_data", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text = ""
            difficulties = []
            explicit_assist = False
            assist_type = None
            support_requests = []
            prev_interactions = 0
        elif scenario_category == "no_consent":
            _, eng_history = build_weekly_observations(
                "stable", base_lms, base_att, base_assign, base_perf, False, base_time
            )
            feedback_text = rng.choice(NORMAL_FEEDBACK_TEMPLATES)
            difficulties = []
            explicit_assist = False
            assist_type = None
            support_requests = []
            prev_interactions = 0
        elif scenario_category == "proactive_engagement_decline":
            _, eng_history = build_weekly_observations(
                "sustained_decline", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text = ""
            difficulties = []
            explicit_assist = False
            assist_type = None
            support_requests = []
            prev_interactions = int(np_rng.integers(0, 2))
        elif scenario_category == "resolved_support_request":
            _, eng_history = build_weekly_observations(
                "stable", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text = rng.choice(RESOLVED_FEEDBACK_TEMPLATES)
            difficulties = []
            explicit_assist = False
            assist_type = None
            created_at = (base_time - timedelta(days=int(np_rng.integers(10, 25)))).isoformat()
            resolved_at = (base_time - timedelta(days=int(np_rng.integers(1, 5)))).isoformat()
            support_requests = [
                {
                    "request_id": f"REQ-{2001 + idx}-1",
                    "created_at": created_at,
                    "category": "Academic Advising",
                    "department": department,
                    "status": "resolved",
                    "days_waiting": 4,
                    "resolved_at": resolved_at,
                }
            ]
            prev_interactions = int(np_rng.integers(1, 4))
        elif scenario_category == "active_support_history":
            _, eng_history = build_weekly_observations(
                "sustained_decline", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text, difficulties, assist_type = rng.choice(EMERGING_FEEDBACK_TEMPLATES)
            explicit_assist = True
            days_wait = int(np_rng.integers(4, 10))
            req_time = (base_time - timedelta(days=days_wait)).isoformat()
            support_requests = [
                {
                    "request_id": f"REQ-{2001 + idx}-1",
                    "created_at": req_time,
                    "category": assist_type,
                    "department": department,
                    "status": "in_progress",
                    "days_waiting": days_wait,
                    "resolved_at": None,
                }
            ]
            prev_interactions = 1
        else:  # emerging_support_need
            _, eng_history = build_weekly_observations(
                "sustained_decline", base_lms, base_att, base_assign, base_perf, True, base_time
            )
            feedback_text, difficulties, assist_type = rng.choice(EMERGING_FEEDBACK_TEMPLATES)
            explicit_assist = True
            num_reqs = int(np_rng.integers(1, 4))
            support_requests = []
            for r_i in range(num_reqs):
                days_wait = int(np_rng.integers(5, 22))
                req_time = (base_time - timedelta(days=days_wait)).isoformat()
                support_requests.append(
                    {
                        "request_id": f"REQ-{2001 + idx}-{r_i + 1}",
                        "created_at": req_time,
                        "category": assist_type,
                        "department": department,
                        "status": "open" if r_i == 0 or rng.random() < 0.7 else "in_progress",
                        "days_waiting": days_wait,
                        "resolved_at": None,
                    }
                )
            prev_interactions = int(np_rng.integers(0, 3))

        checkin_time = (base_time - timedelta(days=int(np_rng.integers(0, 4)))).isoformat()
        checkins = (
            [
                {
                    "checkin_id": f"CHK-{3001 + idx}",
                    "timestamp": checkin_time,
                    "feedback_text": feedback_text,
                    "self_reported_academic_difficulties": difficulties,
                    "explicit_assistance_requested": explicit_assist,
                    "requested_assistance_type": assist_type,
                }
            ]
            if feedback_text or explicit_assist or difficulties
            else []
        )

        student_record: dict[str, Any] = {
            "student_id": student_id,
            "name": name,
            "department": department,
            "year_of_study": year_of_study,
            "scenario_category": scenario_category,
            "consent_engagement_tracking": consent_tracking,
            "engagement_history": eng_history,
            "voluntary_checkins": checkins,
            "support_requests": support_requests,
            "unresolved_requests_count": sum(
                1 for r in support_requests if r["status"] in {"open", "in_progress"}
            ),
            "max_days_waiting": max(
                (r["days_waiting"] for r in support_requests if r["status"] != "resolved"),
                default=0,
            ),
            "previous_support_interactions": prev_interactions,
            "is_synthetic": True,
        }
        students.append(student_record)

        flat_rows.append(
            {
                "student_id": student_id,
                "department": department,
                "year_of_study": year_of_study,
                "scenario_category": scenario_category,
                "total_requests_30d": len(support_requests),
                "unresolved_requests_count": student_record["unresolved_requests_count"],
                "max_days_waiting": student_record["max_days_waiting"],
                "engagement_drop_pct": (
                    eng_history["engagement_drop_pct"]
                    if consent_tracking and eng_history["engagement_drop_pct"] is not None
                    else 0.0
                ),
                "attendance_rate_current": (
                    eng_history["attendance_rate_current"]
                    if consent_tracking and eng_history["attendance_rate_current"] is not None
                    else 0.85
                ),
                "previous_support_interactions": prev_interactions,
                "explicit_assistance_requested": int(explicit_assist),
            }
        )

    if save_to_disk:
        SYNTHETIC_DIR.mkdir(parents=True, exist_ok=True)
        with (SYNTHETIC_DIR / "students.json").open("w", encoding="utf-8") as f:
            json.dump(students, f, indent=2)
        pd.DataFrame(flat_rows).to_csv(SYNTHETIC_DIR / "students.csv", index=False)

    summary = {
        "total_students": len(students),
        "normal_count": sum(1 for s in students if s["scenario_category"] == "normal"),
        "temporary_fluctuation_count": sum(
            1 for s in students if s["scenario_category"] == "temporary_fluctuation"
        ),
        "insufficient_history_count": sum(
            1 for s in students if s["scenario_category"] == "insufficient_history"
        ),
        "missing_data_count": sum(
            1 for s in students if s["scenario_category"] == "missing_data"
        ),
        "no_consent_count": sum(
            1 for s in students if s["scenario_category"] == "no_consent"
        ),
        "proactive_engagement_decline_count": sum(
            1 for s in students if s["scenario_category"] == "proactive_engagement_decline"
        ),
        "emerging_support_need_count": sum(
            1 for s in students if s["scenario_category"] == "emerging_support_need"
        ),
        "active_support_history_count": sum(
            1 for s in students if s["scenario_category"] == "active_support_history"
        ),
        "resolved_support_request_count": sum(
            1 for s in students if s["scenario_category"] == "resolved_support_request"
        ),
        "consented_count": sum(1 for s in students if s["consent_engagement_tracking"]),
        "unconsented_count": sum(1 for s in students if not s["consent_engagement_tracking"]),
        "departments_represented": len({s["department"] for s in students}),
    }

    return {
        "students": students,
        "summary": summary,
        "metadata": {
            "seed": seed,
            "is_synthetic": True,
            "generated_at": base_time.isoformat(),
            "saved_to_disk": save_to_disk,
        },
    }
