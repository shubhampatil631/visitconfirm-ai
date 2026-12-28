import json
from datetime import date, timedelta
from pathlib import Path

import psycopg
import pytest

from app.db.mongo import get_db, get_human_handoffs
from app.db.postgres import get_conn
from app.db.seed import seed
from app.graph.call_graph import build_call_graph

SCENARIOS_PATH = Path(__file__).with_name("scenarios.json")


def _load_scenarios():
    return json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))


def _get_visit(index: int) -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT v.id AS visit_id, v.customer_id, c.name AS customer_name,
                   v.appliance, v.slot AS current_slot
            FROM visits v
            JOIN customers c ON c.id = v.customer_id
            ORDER BY v.id;
            """
        ).fetchall()
    return dict(rows[index])


@pytest.fixture(scope="module")
def graph():
    seed()
    db = get_db()
    db.transcripts.delete_many({})
    db.extractions.delete_many({})
    db.decision_logs.delete_many({})
    return build_call_graph()


@pytest.mark.parametrize("scenario", _load_scenarios(), ids=lambda s: f"case_{s['case']}")
def test_call_graph_scenarios(graph, scenario):
    visit = _get_visit(scenario["visit_index"])
    result = graph.invoke(
        {
            **visit,
            "key_events": scenario["key_events"],
            "customer_replies": scenario["customer_replies"],
            "reply_index": 0,
            "asked_clarification": False,
        }
    )
    case_num = scenario["case"]
    print(f"\n[Case {case_num}] {scenario['name']}")
    print(f"  route={result['route']} | reason={result['reason']}")
    print(f"  agent_message={result['agent_message']}")
    if result.get("extracted"):
        print(f"  extracted={json.dumps(result['extracted'])}")

    if case_num in (3, 4):
        print("  --- Full conversation ---")
        for m in result["transcript"]:
            print(f"    {m['role']}: {m['text']}")

    assert result["route"] == scenario["expected_route"]

    with get_conn() as conn:
        responses = list(
            conn.execute(
                "SELECT outcome, key_pressed FROM call_responses WHERE visit_id = %s ORDER BY id;",
                (visit["visit_id"],),
            ).fetchall()
        )
        visit_row = conn.execute(
            "SELECT status, slot FROM visits WHERE id = %s;", (visit["visit_id"],)
        ).fetchone()
        booked_count = conn.execute(
            "SELECT COUNT(*) AS n FROM schedule WHERE visit_id = %s;", (visit["visit_id"],)
        ).fetchone()["n"]
        customer_dnd = conn.execute(
            "SELECT dnd FROM customers WHERE id = %s;", (visit["customer_id"],)
        ).fetchone()["dnd"]

    # Never freed or auto-booked for any of these 8 edge cases.
    assert visit_row["status"] != "cancelled"
    assert booked_count == 0

    if case_num == 1:
        invalid_tries = [r for r in responses if r["outcome"] == "invalid_key"]
        assert len(invalid_tries) == 3
    elif case_num == 2:
        no_answers = [r for r in responses if r["outcome"] == "no_answer"]
        assert len(no_answers) == 2
        assert visit_row["slot"] == visit["current_slot"]
    elif case_num == 3:
        assert result.get("asked_clarification") is True
        prompts = [m for m in result["transcript"] if "cancel or reschedule" in m["text"].lower()]
        assert len(prompts) == 1
    elif case_num == 4:
        assert result.get("asked_clarification") is True
        prompts = [m for m in result["transcript"] if "just to confirm" in m["text"].lower()]
        assert len(prompts) == 1
        assert result["extracted"]["intent"] == "reschedule"
        assert result["extracted"]["slot"] == "14-16"
        assert result["extracted"]["slot_certainty"] == "tentative"
        assert visit_row["slot"] == "14-16"
    elif case_num == 5:
        assert "full" in result["agent_message"].lower()
        assert "10-12" in result["agent_message"]
    elif case_num == 6:
        assert "switch off" in result["agent_message"].lower()
        assert result["extracted"]["urgent"] is True
    elif case_num == 7:
        assert "human" in result["agent_message"].lower()
    elif case_num == 8:
        assert customer_dnd is True
        assert result["extracted"]["opt_out"] is True

    # Every call must be logged to MongoDB decision_logs as human handoff.
    handoffs = [d for d in get_human_handoffs() if d["visit_id"] == visit["visit_id"]]
    assert len(handoffs) >= 1


def test_scheduler_waiting_list_and_reserved_slots():
    """Cancelled slots fill from waiting list; human/DND slots stay held; no double-booking."""
    from app.graph.schedule_graph import build_schedule_graph

    seed()
    db = get_db()
    db.decision_logs.delete_many({})
    tomorrow = date.today() + timedelta(days=1)

    with get_conn() as conn:
        tech_count = conn.execute(
            "SELECT COUNT(*) AS n FROM technicians WHERE active = TRUE;"
        ).fetchone()["n"]
        visit_ids = [
            r["id"] for r in conn.execute("SELECT id FROM visits ORDER BY id;").fetchall()
        ]
        # 10-12: v0 confirmed, v1 human (held) -> 2 used, 1 free
        # 12-14: v2 cancelled (freed), v3 confirmed -> 1 used, 2 free
        # 14-16: v4 reschedule->10-12 (takes last 10-12 slot), v5 cancelled, v6 human (held)
        # 16-18: v7 human (held), v8 dnd (held), v9 confirmed -> 3 used, 0 free
        updates = [
            (visit_ids[0], "confirmed", "10-12"),
            (visit_ids[1], "human", "10-12"),
            (visit_ids[2], "cancelled", "12-14"),
            (visit_ids[3], "confirmed", "12-14"),
            (visit_ids[4], "reschedule", "10-12"),
            (visit_ids[5], "cancelled", "14-16"),
            (visit_ids[6], "human", "14-16"),
            (visit_ids[7], "human", "16-18"),
            (visit_ids[8], "dnd", "16-18"),
            (visit_ids[9], "confirmed", "16-18"),
        ]
        for vid, status, slot in updates:
            conn.execute(
                "UPDATE visits SET status = %s, slot = %s WHERE id = %s;",
                (status, slot, vid),
            )
        conn.commit()

    build_schedule_graph().invoke({})

    with get_conn() as conn:
        sched = list(conn.execute("SELECT * FROM schedule WHERE visit_date = %s;", (tomorrow,)).fetchall())
        wl_scheduled = conn.execute(
            "SELECT COUNT(*) AS n FROM waiting_list WHERE status = 'scheduled';"
        ).fetchone()["n"]
        held_by_slot = {
            r["slot"]: r["n"]
            for r in conn.execute(
                "SELECT slot, COUNT(*) AS n FROM visits WHERE status IN ('human', 'dnd') GROUP BY slot;"
            ).fetchall()
        }

    # No duplicate technician slot.
    keys = [(r["technician_id"], r["visit_date"], r["slot"]) for r in sched]
    assert len(keys) == len(set(keys))

    # Every schedule row and Mongo decision log has a non-empty one-line reason.
    assert all(r["reason"].strip() and "\n" not in r["reason"] for r in sched)
    logs = list(db.decision_logs.find({}))
    assert all(d["reason"].strip() and "\n" not in d["reason"] for d in logs)

    # Cancelled slots are filled from waiting list (4 free slots total across 12-14 and 14-16).
    assert wl_scheduled == 4

    # Human/DND slots must never be given to waiting-list customers (total <= tech_count per slot).
    sched_by_slot: dict[str, int] = {}
    for r in sched:
        sched_by_slot[r["slot"]] = sched_by_slot.get(r["slot"], 0) + 1
    for slot in ("10-12", "12-14", "14-16", "16-18"):
        assert sched_by_slot.get(slot, 0) + held_by_slot.get(slot, 0) <= tech_count


def test_double_booking_prevented():
    """PostgreSQL UNIQUE(technician_id, visit_date, slot) must block duplicate bookings."""
    tomorrow = date.today() + timedelta(days=1)
    with get_conn() as conn:
        tech_id = conn.execute("SELECT id FROM technicians ORDER BY id LIMIT 1;").fetchone()["id"]
        visits = conn.execute("SELECT id FROM visits ORDER BY id LIMIT 2;").fetchall()
        v1, v2 = visits[0]["id"], visits[1]["id"]
        conn.execute("DELETE FROM schedule WHERE visit_date = %s;", (tomorrow,))
        conn.execute(
            "INSERT INTO schedule (visit_id, technician_id, visit_date, slot, reason) "
            "VALUES (%s, %s, %s, '10-12', 'first booking');",
            (v1, tech_id, tomorrow),
        )
        conn.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):
            with conn.transaction():
                conn.execute(
                    "INSERT INTO schedule (visit_id, technician_id, visit_date, slot, reason) "
                    "VALUES (%s, %s, %s, '10-12', 'duplicate booking');",
                    (v2, tech_id, tomorrow),
                )
        conn.execute("DELETE FROM schedule WHERE visit_date = %s;", (tomorrow,))
        conn.commit()
