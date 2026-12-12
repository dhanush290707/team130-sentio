"""Standalone interactive CLI test harness for Sentio AI/ML and ServiceNow modules.

Run inside Pipenv:
    pipenv run python test_module.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import Any, Callable

from dotenv import load_dotenv

load_dotenv()


def _pp(label: str, data: Any) -> None:
    print(f"\n--- {label} ---")
    if isinstance(data, (dict, list)):
        print(json.dumps(data, indent=2, default=str))
    else:
        print(data)


def _run_step(name: str, fn: Callable[[], bool]) -> None:
    print(f"\n{'=' * 60}\nRUNNING: {name}\n{'=' * 60}")
    start = time.perf_counter()
    try:
        passed = fn()
    except Exception as exc:
        elapsed = time.perf_counter() - start
        print(f"\n[FAIL] {name} raised {type(exc).__name__}: {exc} ({elapsed:.3f}s)")
        return
    elapsed = time.perf_counter() - start
    status = "PASS" if passed else "FAIL"
    print(f"\n[{status}] {name} ({elapsed:.3f}s)")


def test_1_synthetic_dataset() -> bool:
    from backend.data import generate_synthetic_dataset

    inputs = {"num_students": 20, "seed": 42, "save_to_disk": False}
    _pp("Input Parameters", inputs)
    result = generate_synthetic_dataset(**inputs)
    _pp("Dataset Summary", result["summary"])
    _pp("Sample Student Record (First)", result["students"][0])
    return result["summary"]["total_students"] == 20


def test_2_rule_based_detection() -> bool:
    from backend.data import get_demo_scenario
    from backend.ml import RuleConfig, evaluate_rules

    scenario = get_demo_scenario("repeated_requests")
    student = scenario["student_data"]
    cfg = RuleConfig()
    _pp("Input Student (repeated_requests)", {
        "student_id": student["student_id"],
        "support_requests_count": len(student["support_requests"]),
        "max_days_waiting": student["max_days_waiting"],
        "engagement_drop_pct": student["engagement_history"]["engagement_drop_pct"],
    })
    _pp("Rule Thresholds", cfg.__dict__)
    triggered = evaluate_rules(student, config=cfg)
    _pp("Triggered Rules", triggered)
    return len(triggered) >= 1


def test_3_isolation_forest() -> bool:
    from backend.data import get_demo_scenario
    from backend.ml import detect_operational_anomaly, evaluate_isolation_forest

    eval_metrics = evaluate_isolation_forest(seed=42)
    _pp("Cohort Evaluation (Synthetic)", eval_metrics)

    normal_stu = get_demo_scenario("normal")["student_data"]
    flagged_stu = get_demo_scenario("repeated_requests")["student_data"]
    normal_res = detect_operational_anomaly(normal_stu)
    flagged_res = detect_operational_anomaly(flagged_stu)
    _pp("Normal Student ML Result", normal_res)
    _pp("Repeated-Requests Student ML Result", flagged_res)
    return (
        normal_res["model_name"] == "IsolationForest"
        and isinstance(flagged_res["is_operational_anomaly"], bool)
    )


def test_4_nlp_feedback() -> bool:
    from backend.nlp import analyze_feedback

    sample_text = (
        "I am falling behind in Calculus II and missed two lectures this week. "
        "I submitted two requests already and haven't heard back. "
        "Could I get peer tutoring and academic advising?"
    )
    _pp("Input Feedback Text", sample_text)
    analysis = analyze_feedback(sample_text)
    _pp("NLP Analysis Output", analysis)
    return bool(analysis["explicit_concerns"] and analysis["requested_assistance"])


def test_5_live_nemotron() -> bool:
    from backend.integrations.nvidia import summarize_feedback_and_observations

    api_key_set = bool(os.getenv("NVIDIA_API_KEY", "").strip())
    _pp("NVIDIA Config Check (Secrets Hidden)", {
        "NVIDIA_API_KEY_configured": api_key_set,
        "NVIDIA_BASE_URL": os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        "NVIDIA_MODEL": os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b"),
    })
    if not api_key_set:
        print("NVIDIA_API_KEY is not set in .env; cannot perform live API test.")
        return False

    sample_feedback = "I've submitted two requests for academic extensions and haven't heard back."
    sample_rules = [{"reason": "Unresolved support request waiting 14 days."}]
    result = summarize_feedback_and_observations(
        feedback_text=sample_feedback,
        triggered_rules=sample_rules,
        explicit_concerns=["unanswered_or_delayed_support"],
    )
    _pp("Live Nemotron Response", result)
    # Do not silently pass on fallback
    return result.get("llm_mode") == "nvidia_nim"


def test_6_faiss_retrieval() -> bool:
    from backend.rag import retrieve_support_resources

    query = "emergency bursary financial stress textbook access"
    _pp("Search Query", query)
    hits = retrieve_support_resources(query, top_k=3)
    _pp("Retrieved University Resources (FAISS)", hits)
    return len(hits) >= 1


def test_7_rag_recommendations() -> bool:
    from backend.rag import generate_recommendation

    observations = {
        "student_id": "DEMO-STU-03",
        "department": "Mechanical Engineering",
        "feedback_text": "I need quiet-room exam accommodations but was bounced between three offices.",
        "explicit_concerns": ["accessibility_or_accommodations", "fragmented_department_navigation"],
        "requested_assistance": ["Accessibility Services"],
    }
    _pp("Input Observations", observations)
    rec = generate_recommendation(observations, top_k=3)
    _pp("RAG Recommendation Output", rec)
    return (
        rec.get("llm_mode") == "nvidia_nim"
        and bool(rec.get("recommended_support_action"))
        and bool(rec.get("supporting_resource_references"))
    )


def test_8_explainable_alert() -> bool:
    from backend.data import get_demo_scenario
    from backend.ml import generate_explainable_alert

    student = get_demo_scenario("unresolved_request")["student_data"]
    _pp("Input Student", {"student_id": student["student_id"], "department": student["department"]})
    alert = generate_explainable_alert(student)
    _pp("Explainable Alert Output", alert)
    return (
        alert["alert_generated"] is True
        and alert["human_review_status"] == "pending_coordinator_review"
    )


def test_9_servicenow_mock() -> bool:
    from backend.integrations.servicenow import (
        check_servicenow_connection,
        create_support_task,
        get_support_task_status,
        reset_mock_store,
        sync_support_task,
    )

    prev_mode = os.environ.get("SERVICENOW_MODE")
    os.environ["SERVICENOW_MODE"] = "mock"
    try:
        reset_mock_store()
        conn = check_servicenow_connection()
        _pp("1. Mock Connection Check", conn)

        approved_action = {
            "student_id": "DEMO-STU-01",
            "alert_id": "DEMO-ALERT-01",
            "suggested_department": "Academic Advising",
            "recommended_support_action": "Coordinate advisor outreach for repeated requests.",
            "operational_priority": "high",
            "approved_by_coordinator": True,
        }
        _pp("2. Coordinator-Approved Input", approved_action)
        created = create_support_task(approved_action)
        _pp("3. Created Mock Task", created)

        dup = create_support_task(approved_action)
        _pp("4. Duplicate Prevention Check", {"task_id": dup["task_id"], "duplicate_prevented": dup["duplicate_prevented"]})

        synced = sync_support_task(created["task_id"], follow_up_notes="Coordinator scheduled check-in.")
        _pp("5. Synced Task Status", synced)

        fetched = get_support_task_status(created["task_id"])
        return (
            conn["simulated"] is True
            and created["simulated"] is True
            and created["status"] == "Open"
            and dup["duplicate_prevented"] is True
            and fetched["status"] == "In Progress"
        )
    finally:
        if prev_mode is None:
            os.environ.pop("SERVICENOW_MODE", None)
        else:
            os.environ["SERVICENOW_MODE"] = prev_mode


def test_10_servicenow_live() -> bool:
    from backend.integrations.servicenow import (
        DEFAULT_TABLE_NAME,
        check_servicenow_connection,
        create_support_task,
        sync_support_task,
        verify_servicenow_permissions_readonly,
    )

    has_url = bool(os.getenv("SERVICENOW_INSTANCE_URL", "").strip())
    has_user = bool(os.getenv("SERVICENOW_USERNAME", "").strip())
    has_auth = bool(os.getenv("SERVICENOW_PASSWORD", "").strip())
    table_name = os.getenv("SERVICENOW_TABLE", DEFAULT_TABLE_NAME).strip() or DEFAULT_TABLE_NAME
    _pp("ServiceNow Live Config Check (Secrets Hidden)", {
        "instance_url_configured": has_url,
        "username_configured": has_user,
        "auth_configured": has_auth,
        "table": table_name,
    })
    if not (has_url and has_user and has_auth):
        print("Missing ServiceNow credentials in .env; cannot perform live connectivity test.")
        return False

    prev_mode = os.environ.get("SERVICENOW_MODE")
    os.environ["SERVICENOW_MODE"] = "live"
    try:
        conn = check_servicenow_connection()
        _pp("1. Live Connection Result", conn)
        if not conn.get("connected") or conn.get("simulated"):
            return False

        perms = verify_servicenow_permissions_readonly()
        _pp("2. Read-Only Permission Inspection", perms)

        unapproved_blocked = False
        try:
            create_support_task({
                "student_id": "DEMO-STU-UNAPPROVED",
                "suggested_department": "Academic Advising",
                "recommended_support_action": "Should be rejected",
                "approved_by_coordinator": False,
            })
        except ValueError:
            unapproved_blocked = True
        _pp("3. Unapproved Task Rejection Check", {"rejected": unapproved_blocked})

        confirm = input(
            "\nOptional: Create a synthetic test record in the live ServiceNow PDI? "
            "(type 'yes' to confirm, anything else to skip): "
        ).strip().lower()
        if confirm == "yes":
            payload = {
                "student_id": "DEMO-STU-LIVE-TEST",
                "alert_id": f"LIVE-TEST-{int(time.time())}",
                "suggested_department": "Academic Advising",
                "recommended_support_action": "Synthetic connectivity & workflow test from Sentio test_module.py",
                "operational_priority": "low",
                "approved_by_coordinator": True,
            }
            task = create_support_task(payload)
            _pp("4. Created Live ServiceNow Record", task)

            dup = create_support_task(payload)
            _pp("5. Duplicate Prevention Check", {
                "task_id": dup.get("task_id"),
                "correlation_id": dup.get("correlation_id"),
                "duplicate_prevented": dup.get("duplicate_prevented"),
            })

            synced = sync_support_task(
                task["task_id"],
                follow_up_notes="Verified follow-up note update via test_module.py.",
                wait_for_workflow_seconds=2.5,
            )
            _pp("6. Synced Record (Workflow & Follow-Up Notes)", synced)
            return (
                task.get("simulated") is False
                and bool(task.get("task_id"))
                and dup.get("duplicate_prevented") is True
            )
        print("Skipped live record creation; read-only connectivity & permissions verified.")
        return perms.get("sentio_table_accessible", False) and unapproved_blocked
    finally:
        if prev_mode is None:
            os.environ.pop("SERVICENOW_MODE", None)
        else:
            os.environ["SERVICENOW_MODE"] = prev_mode


def test_11_end_to_end_pipeline() -> bool:
    from backend.data import list_demo_scenarios
    from backend.ml import run_demo_scenario

    scenarios = list_demo_scenarios()
    _pp("Available Demo Scenarios", scenarios)
    choice = input("\nEnter scenario_id (default 'repeated_requests'): ").strip() or "repeated_requests"
    result = run_demo_scenario(choice)
    _pp("End-to-End Pipeline Output", {
        "scenario_id": result["scenario_id"],
        "alert_generated": result["alert_generated"],
        "triggered_rules_count": len(result["triggered_rules"]),
        "ml_is_anomaly": result["ml_demonstration_results"]["is_operational_anomaly"],
        "nlp_concerns": result["feedback_analysis"]["explicit_concerns"],
        "retrieved_resource_ids": [r["resource_id"] for r in result["retrieved_resources"]],
        "recommended_support_action": result["recommended_support_action"],
        "human_review_status": (
            result["explainable_alert"]["human_review_status"]
            if result["explainable_alert"]
            else "not_required"
        ),
    })
    return True


def test_12_run_all_automated() -> bool:
    cmd = [sys.executable, "-m", "pytest", "-v", "backend/tests"]
    _pp("Executing Complete Automated Test Suite", " ".join(cmd))
    proc = subprocess.run(cmd, check=False)
    return proc.returncode == 0


MENU_OPTIONS: dict[str, tuple[str, Callable[[], bool]]] = {
    "1": ("Test synthetic dataset generation", test_1_synthetic_dataset),
    "2": ("Test rule-based early warning detection", test_2_rule_based_detection),
    "3": ("Test Isolation Forest anomaly detection", test_3_isolation_forest),
    "4": ("Test NLP feedback analysis", test_4_nlp_feedback),
    "5": ("Test live NVIDIA Nemotron API connectivity", test_5_live_nemotron),
    "6": ("Test FAISS resource retrieval", test_6_faiss_retrieval),
    "7": ("Test RAG-based recommendations", test_7_rag_recommendations),
    "8": ("Test explainable alert generation", test_8_explainable_alert),
    "9": ("Test ServiceNow mock integration", test_9_servicenow_mock),
    "10": ("Test live ServiceNow connectivity", test_10_servicenow_live),
    "11": ("Test the complete end-to-end AI pipeline", test_11_end_to_end_pipeline),
    "12": ("Run all automated tests", test_12_run_all_automated),
}


def main() -> None:
    while True:
        print("\n=== Sentio AI/ML & ServiceNow Module Tester ===")
        for key, (label, _) in MENU_OPTIONS.items():
            print(f"{key:>2}. {label}.")
        print(" 0. Exit.")

        choice = input("\nSelect an option: ").strip()
        if choice == "0":
            print("Exiting Sentio module tester.")
            break
        if choice not in MENU_OPTIONS:
            print(f"Invalid option '{choice}'. Please choose 0-12.")
            continue

        label, fn = MENU_OPTIONS[choice]
        _run_step(label, fn)


if __name__ == "__main__":
    main()
