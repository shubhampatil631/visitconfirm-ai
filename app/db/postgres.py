import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def get_conn() -> psycopg.Connection:
    url = os.getenv(
        "POSTGRES_URL", "postgresql://shramii:shramii@localhost:5432/visitconfirm"
    )
    return psycopg.connect(url, row_factory=dict_row)


def init_db() -> None:
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_conn() as conn:
        conn.execute(sql)
        conn.commit()


def get_tomorrow_schedule() -> list[dict]:
    query = """
        SELECT t.name, s.slot, c.name AS customer, s.reason
        FROM schedule s
        JOIN technicians t ON t.id = s.technician_id
        JOIN visits v ON v.id = s.visit_id
        JOIN customers c ON c.id = v.customer_id
        WHERE s.visit_date = CURRENT_DATE + 1
        ORDER BY t.name, s.slot;
    """
    with get_conn() as conn:
        return list(conn.execute(query).fetchall())


def save_call_response(
    visit_id: int,
    attempt: int,
    key_pressed: str | None,
    outcome: str,
    raw_reply: str | None = None,
    language: str | None = None,
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO call_responses (visit_id, attempt, key_pressed, outcome, raw_reply, language)
            VALUES (%s, %s, %s, %s, %s, %s);
            """,
            (visit_id, attempt, key_pressed, outcome, raw_reply, language),
        )
        conn.commit()


def update_visit(
    visit_id: int,
    status: str,
    problem: str | None = None,
    landmark: str | None = None,
    slot: str | None = None,
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE visits
            SET status = %s,
                problem = COALESCE(%s, problem),
                landmark = COALESCE(%s, landmark),
                slot = COALESCE(%s, slot)
            WHERE id = %s;
            """,
            (status, problem, landmark, slot, visit_id),
        )
        conn.commit()


def set_customer_dnd(customer_id: int) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE customers SET dnd = TRUE WHERE id = %s;",
            (customer_id,),
        )
        conn.commit()

