from typing import Optional, TypedDict


class CallState(TypedDict, total=False):
    visit_id: int
    customer_id: int
    customer_name: str
    appliance: str
    current_slot: str
    # Scripted simulation inputs
    key_events: list[str]
    customer_replies: list[str]
    # Runtime tracking
    reply_index: int
    choice: str
    agent_message: str
    transcript: list[dict]
    extracted: Optional[dict]
    asked_clarification: bool
    route: str
    reason: str
    error: Optional[str]
