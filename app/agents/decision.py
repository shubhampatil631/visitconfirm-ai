from datetime import date, timedelta

from psycopg import errors as pg_errors

from app.db.mongo import save_decision_log
from app.db.postgres import get_conn

SLOTS = ("10-12", "12-14", "14-16", "16-18")


def get_free_slots(visit_date: date | None = None) -> list[str]:
    """Slots with fewer than the active technician count booked/confirmed/pending."""
    target = visit_date or (date.today() + timedelta(days=1))
    with get_conn() as conn:
        tech_count = conn.execute(
            "SELECT COUNT(*) AS n FROM technicians WHERE active = TRUE;"
        ).fetchone()["n"]
        rows = conn.execute(
            """
            SELECT slot, COUNT(*) AS n
            FROM visits
            WHERE visit_date = %s AND status IN ('pending', 'confirmed', 'reschedule', 'human')
            GROUP BY slot;
            """,
            (target,),
        ).fetchall()
    counts = {r["slot"]: r["n"] for r in rows}
    return [s for s in SLOTS if counts.get(s, 0) < tech_count]


def build_schedule(state: dict) -> dict:
    """Deterministic scheduler: confirmed -> reschedules -> waiting list."""
    visit_date = date.today() + timedelta(days=1)
    decisions: list[dict] = []

    with get_conn() as conn:
        techs = list(
            conn.execute(
                "SELECT id, name FROM technicians WHERE active = TRUE ORDER BY id;"
            ).fetchall()
        )
        visits = list(
            conn.execute(
                """
                SELECT v.id, v.customer_id, c.name AS customer_name, v.slot,
                       v.appliance, v.status
                FROM visits v
                JOIN customers c ON c.id = v.customer_id
                WHERE v.visit_date = %s
                ORDER BY v.id;
                """,
                (visit_date,),
            ).fetchall()
        )
        waitlist = list(
            conn.execute(
                """
                SELECT w.id, w.customer_id, c.name AS customer_name,
                       w.preferred_slot, w.appliance, w.position
                FROM waiting_list w
                JOIN customers c ON c.id = w.customer_id
                WHERE w.visit_date = %s AND w.status = 'waiting'
                ORDER BY w.position;
                """,
                (visit_date,),
            ).fetchall()
        )

        # Reset tomorrow's schedule before rebuilding.
        conn.execute("DELETE FROM schedule WHERE visit_date = %s;", (visit_date,))
        conn.commit()

        # Track taken (tech_id, slot) pairs in memory; DB UNIQUE constraint is the hard guard.
        taken: set[tuple[int, str]] = set()

        def assign_slot(visit_id: int, preferred_slot: str, reason: str, customer: str) -> bool:
            for tech in techs:
                key = (tech["id"], preferred_slot)
                if key in taken:
                    continue
                try:
                    with conn.transaction():
                        conn.execute(
                            """
                            INSERT INTO schedule (visit_id, technician_id, visit_date, slot, reason)
                            VALUES (%s, %s, %s, %s, %s);
                            """,
                            (visit_id, tech["id"], visit_date, preferred_slot, reason),
                        )
                    taken.add(key)
                    decisions.append(
                        {
                            "visit_id": visit_id,
                            "customer_name": customer,
                            "route": "scheduled",
                            "reason": f"Assigned {tech['name']} for {preferred_slot}: {reason}",
                        }
                    )
                    return True
                except pg_errors.UniqueViolation:
                    taken.add(key)
            return False

        # 1. Keep confirmed visits in their slot.
        for v in [x for x in visits if x["status"] == "confirmed"]:
            if not assign_slot(v["id"], v["slot"], "Confirmed by customer", v["customer_name"]):
                decisions.append(
                    {
                        "visit_id": v["id"],
                        "customer_name": v["customer_name"],
                        "route": "human",
                        "reason": f"No technician free in confirmed slot {v['slot']}.",
                    }
                )

        # 2. Place reschedules if requested slot has capacity.
        for v in [x for x in visits if x["status"] == "reschedule"]:
            if not assign_slot(v["id"], v["slot"], "Rescheduled slot available", v["customer_name"]):
                decisions.append(
                    {
                        "visit_id": v["id"],
                        "customer_name": v["customer_name"],
                        "route": "human",
                        "reason": f"Requested reschedule slot {v['slot']} is full.",
                    }
                )

        # 3. Record human, dnd, and cancelled visits explicitly (no auto-booking).
        # Reserve slots for human/dnd so waiting-list customers cannot take them until reviewed.
        for v in [x for x in visits if x["status"] in ("human", "dnd", "cancelled")]:
            route = "human" if v["status"] in ("human", "dnd") else "cancelled"
            if v["status"] in ("human", "dnd"):
                free_tech = next((t for t in techs if (t["id"], v["slot"]) not in taken), None)
                if free_tech:
                    taken.add((free_tech["id"], v["slot"]))
            reason = {
                "human": f"Slot {v['slot']} held for human follow-up; not given to waiting list.",
                "dnd": f"Customer opted out (DND); slot {v['slot']} held for human review.",
                "cancelled": f"Cancelled by customer; slot {v['slot']} freed for waiting list.",
            }[v["status"]]
            decisions.append(
                {
                    "visit_id": v["id"],
                    "customer_name": v["customer_name"],
                    "route": route,
                    "reason": reason,
                }
            )

        # 4. Fill remaining free slots from the waiting list in position order.
        for w in waitlist:
            ordered_slots = [w["preferred_slot"]] + [s for s in SLOTS if s != w["preferred_slot"]]
            placed = False
            for slot in ordered_slots:
                free_tech = next((t for t in techs if (t["id"], slot) not in taken), None)
                if not free_tech:
                    continue
                with conn.transaction():
                    new_visit = conn.execute(
                        """
                        INSERT INTO visits (customer_id, visit_date, slot, appliance, status)
                        VALUES (%s, %s, %s, %s, 'confirmed')
                        RETURNING id;
                        """,
                        (w["customer_id"], visit_date, slot, w["appliance"]),
                    ).fetchone()
                    reason = (
                        f"Filled freed slot {slot} from waiting list (#{w['position']})"
                    )
                    conn.execute(
                        """
                        INSERT INTO schedule (visit_id, technician_id, visit_date, slot, reason)
                        VALUES (%s, %s, %s, %s, %s);
                        """,
                        (new_visit["id"], free_tech["id"], visit_date, slot, reason),
                    )
                    conn.execute(
                        "UPDATE waiting_list SET status = 'scheduled' WHERE id = %s;",
                        (w["id"],),
                    )
                taken.add((free_tech["id"], slot))
                decisions.append(
                    {
                        "visit_id": new_visit["id"],
                        "customer_name": w["customer_name"],
                        "route": "scheduled",
                        "reason": f"Assigned {free_tech['name']} for {slot}: {reason}",
                    }
                )
                placed = True
                break
            if not placed:
                conn.execute(
                    "UPDATE waiting_list SET status = 'unplaced' WHERE id = %s;",
                    (w["id"],),
                )
                decisions.append(
                    {
                        "visit_id": -w["id"],
                        "customer_name": w["customer_name"],
                        "route": "human",
                        "reason": f"Waiting-list #{w['position']} could not be placed; no free slots.",
                    }
                )
        conn.commit()

    for d in decisions:
        save_decision_log(d["visit_id"], d["customer_name"], d["route"], d["reason"])

    return {"decisions": decisions}
