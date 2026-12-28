import argparse
import json
from pathlib import Path

from app.db.mongo import get_human_handoffs
from app.db.postgres import get_conn, get_tomorrow_schedule
from app.db.seed import seed
from app.graph.call_graph import build_call_graph
from app.graph.schedule_graph import build_schedule_graph

SCENARIOS_PATH = Path(__file__).resolve().parent.parent / "tests" / "scenarios.json"

FULL_DAY_INPUTS = [
    (["1"], ["AC not cooling, near SBI ATM, 10-12 works"]),
    (["no_answer", "no_answer"], []),
    (["2"], []),
    (["1"], ["Microwave not heating, near City Mall, 12-14 confirmed"]),
    (["3"], ["Reschedule my AC visit to 10-12 slot, confirmed"]),
    (["2"], []),
    (["1"], ["Burning smell from washing machine"]),
    (["1"], ["How much will the repair cost?"]),
    (["1"], ["Do not call me again"]),
    (["1"], ["Geyser leaking, near Temple Road, 16-18 confirmed"]),
]


def _get_visits() -> list[dict]:
    with get_conn() as conn:
        return [
            dict(r)
            for r in conn.execute(
                """
                SELECT v.id AS visit_id, v.customer_id, c.name AS customer_name,
                       v.appliance, v.slot AS current_slot
                FROM visits v
                JOIN customers c ON c.id = v.customer_id
                ORDER BY v.id;
                """
            ).fetchall()
        ]


def run_case(case_num: int) -> None:
    seed()
    scenarios = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    scenario = next((s for s in scenarios if s["case"] == case_num), None)
    if not scenario:
        raise SystemExit(f"Case {case_num} not found in scenarios.json")
    visit = _get_visits()[scenario["visit_index"]]
    result = build_call_graph().invoke(
        {
            **visit,
            "key_events": scenario["key_events"],
            "customer_replies": scenario["customer_replies"],
            "reply_index": 0,
            "asked_clarification": False,
        }
    )
    print(f"Case {case_num}: {scenario['name']}")
    print(f"Route: {result['route']} | Reason: {result['reason']}")
    for msg in result["transcript"]:
        print(f"  {msg['role']}: {msg['text']}")


def run_full_day() -> None:
    from app.db.mongo import get_db

    seed()
    db = get_db()
    db.transcripts.delete_many({})
    db.extractions.delete_many({})
    db.decision_logs.delete_many({})

    call_graph = build_call_graph()
    visits = _get_visits()
    for visit, (keys, replies) in zip(visits, FULL_DAY_INPUTS):
        res = call_graph.invoke(
            {
                **visit,
                "key_events": keys,
                "customer_replies": replies,
                "reply_index": 0,
                "asked_clarification": False,
            }
        )
        print(f"Visit {visit['visit_id']} ({visit['customer_name']}): {res['route']} — {res['reason']}")

    build_schedule_graph().invoke({})
    print("\n--- Tomorrow's Schedule (PostgreSQL) ---")
    for row in get_tomorrow_schedule():
        print(f"  {row['name']:6s} | {row['slot']} | {row['customer']:15s} | {row['reason']}")

    print("\n--- Human Handoffs (MongoDB) ---")
    for doc in get_human_handoffs():
        print(f"  visit={doc['visit_id']} | {doc['customer_name']} | {doc['reason']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="VisitConfirm AI CLI")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--case", type=int, help="Run a single test case (1-8)")
    group.add_argument("--full-day", action="store_true", help="Run all 10 visits and scheduler")
    args = parser.parse_args()
    if args.full_day:
        run_full_day()
    else:
        run_case(args.case)
