import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()


def get_db():
    url = os.getenv("MONGO_URL", "mongodb://localhost:27017")
    db_name = os.getenv("MONGO_DB", "visitconfirm")
    return MongoClient(url, serverSelectionTimeoutMS=5000)[db_name]


def save_transcript(visit_id: int, customer_name: str, transcript: list[dict]) -> None:
    get_db().transcripts.insert_one(
        {
            "visit_id": visit_id,
            "customer_name": customer_name,
            "messages": transcript,
            "created_at": datetime.now(timezone.utc),
        }
    )


def save_extraction(visit_id: int, extracted: dict) -> None:
    get_db().extractions.insert_one(
        {
            "visit_id": visit_id,
            "extracted": extracted,
            "created_at": datetime.now(timezone.utc),
        }
    )


def save_decision_log(
    visit_id: int,
    customer_name: str,
    route: str,
    reason: str,
    details: dict | None = None,
) -> None:
    get_db().decision_logs.insert_one(
        {
            "visit_id": visit_id,
            "customer_name": customer_name,
            "route": route,
            "reason": reason,
            "details": details or {},
            "created_at": datetime.now(timezone.utc),
        }
    )


def get_human_handoffs() -> list[dict]:
    return list(get_db().decision_logs.find({"route": "human"}))
