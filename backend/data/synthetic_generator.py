"""Reproducible synthetic student wellbeing & operational dataset generator.

Generates strictly synthetic student records for Track 02 (Early Warning System).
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


def generate_synthetic_dataset(
    num_students: int = 50,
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

    for idx in range(num_students):
        student_id = f"STU-{1001 + idx}"
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        department = DEPARTMENTS[idx % len(DEPARTMENTS)]
        year_of_study = rng.choice(YEARS_OF_STUDY)

        # Distribution: ~55% normal, ~30% emerging support needs, ~15% resolved
        roll = rng.random()
        if roll < 0.55:
            scenario_category = "normal"
        elif roll < 0.85:
            scenario_category = "emerging_support_need"
        else:
            scenario_category = "resolved_support_request"

        consent_tracking = rng.random() > 0.08  # 92% consented

        if scenario_category == "normal":
            lms_4wk = int(np_rng.integers(10, 22))
            lms_curr = max(1, lms_4wk + int(np_rng.integers(-2, 4)))
            att_4wk = round(float(np_rng.uniform(0.82, 0.98)), 2)
            att_curr = round(min(1.0, max(0.75, att_4wk + float(np_rng.uniform(-0.04, 0.04)))), 2)
            feedback_text = rng.choice(NORMAL_FEEDBACK_TEMPLATES)
            difficulties: list[str] = []
            explicit_assist = False
            assist_type = None
            support_requests = []
            prev_interactions = int(np_rng.integers(0, 2))
        elif scenario_category == "resolved_support_request":
            lms_4wk = int(np_rng.integers(9, 18))
            lms_curr = max(2, lms_4wk + int(np_rng.integers(-1, 3)))
            att_4wk = round(float(np_rng.uniform(0.78, 0.94)), 2)
            att_curr = round(min(1.0, max(0.75, att_4wk + float(np_rng.uniform(-0.03, 0.05)))), 2)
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
        else:
            lms_4wk = int(np_rng.integers(10, 20))
            lms_curr = max(1, int(lms_4wk * float(np_rng.uniform(0.25, 0.65))))
            att_4wk = round(float(np_rng.uniform(0.78, 0.95)), 2)
            att_curr = round(max(0.30, att_4wk - float(np_rng.uniform(0.18, 0.40))), 2)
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

        drop_pct = round(max(0.0, (lms_4wk - lms_curr) / max(lms_4wk, 1) * 100.0), 1)
        checkin_time = (base_time - timedelta(days=int(np_rng.integers(0, 4)))).isoformat()

        student_record: dict[str, Any] = {
            "student_id": student_id,
            "name": name,
            "department": department,
            "year_of_study": year_of_study,
            "scenario_category": scenario_category,
            "consent_engagement_tracking": consent_tracking,
            "engagement_history": (
                {
                    "lms_logins_current_week": lms_curr,
                    "lms_logins_4wk_avg": lms_4wk,
                    "attendance_rate_current": att_curr,
                    "attendance_rate_4wk_avg": att_4wk,
                    "engagement_drop_pct": drop_pct,
                }
                if consent_tracking
                else {
                    "lms_logins_current_week": None,
                    "lms_logins_4wk_avg": None,
                    "attendance_rate_current": None,
                    "attendance_rate_4wk_avg": None,
                    "engagement_drop_pct": None,
                }
            ),
            "voluntary_checkins": [
                {
                    "checkin_id": f"CHK-{3001 + idx}",
                    "timestamp": checkin_time,
                    "feedback_text": feedback_text,
                    "self_reported_academic_difficulties": difficulties,
                    "explicit_assistance_requested": explicit_assist,
                    "requested_assistance_type": assist_type,
                }
            ],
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
                "engagement_drop_pct": drop_pct if consent_tracking else 0.0,
                "attendance_rate_current": att_curr if consent_tracking else 0.85,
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
        "emerging_support_need_count": sum(
            1 for s in students if s["scenario_category"] == "emerging_support_need"
        ),
        "resolved_support_request_count": sum(
            1 for s in students if s["scenario_category"] == "resolved_support_request"
        ),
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
