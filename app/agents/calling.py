from app.db.postgres import save_call_response, update_visit
from app.graph.state import CallState

MENU_PROMPT = (
    "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
)

KEY_RESPONSES = {
    "1": ("confirmed", "Thank you. Your visit is confirmed. Please share the problem, landmark, and preferred slot."),
    "2": ("cancelled", "Understood. We have cancelled tomorrow's visit and freed the slot."),
    "3": ("reschedule", "Sure, let's reschedule. Please share the problem, landmark, and preferred slot."),
}


def calling_node(state: CallState) -> dict:
    visit_id = state["visit_id"]
    events = state.get("key_events") or ["no_answer"]
    transcript = list(state.get("transcript") or [])
    transcript.append({"role": "agent", "text": MENU_PROMPT})

    no_answer_count = 0
    invalid_count = 0

    for attempt, event in enumerate(events, start=1):
        event = event.strip().lower()
        transcript.append({"role": "customer", "text": f"[keypress:{event}]"})

        if event in KEY_RESPONSES:
            outcome, reply = KEY_RESPONSES[event]
            save_call_response(visit_id, attempt, event, outcome)
            update_visit(visit_id, status=outcome)
            transcript.append({"role": "agent", "text": reply})
            return {
                "choice": outcome,
                "agent_message": reply,
                "transcript": transcript,
                "route": "cancelled" if outcome == "cancelled" else "detail",
                "reason": f"Customer pressed {event} ({outcome}).",
            }

        if event == "no_answer":
            no_answer_count += 1
            save_call_response(visit_id, attempt, None, "no_answer")
            if no_answer_count >= 2:
                msg = "No answer after retry. Keeping the slot and passing to a human agent."
                save_call_response(visit_id, attempt, None, "human")
                update_visit(visit_id, status="human")
                transcript.append({"role": "agent", "text": msg})
                return {
                    "choice": "human",
                    "agent_message": msg,
                    "transcript": transcript,
                    "route": "human",
                    "reason": "No answer after 1 retry; slot kept for human follow-up.",
                }
            transcript.append({"role": "agent", "text": "No answer. Retrying call once."})
            continue

        # Any other key is invalid; repeat menu up to 2 times (3 tries total).
        invalid_count += 1
        save_call_response(visit_id, attempt, event, "invalid_key")
        if invalid_count >= 3:
            msg = "Too many invalid keys. Passing this call to a human agent."
            save_call_response(visit_id, attempt, event, "human")
            update_visit(visit_id, status="human")
            transcript.append({"role": "agent", "text": msg})
            return {
                "choice": "human",
                "agent_message": msg,
                "transcript": transcript,
                "route": "human",
                "reason": f"Invalid key pressed {invalid_count} times; sent to human.",
            }
        transcript.append({"role": "agent", "text": f"Invalid key. {MENU_PROMPT}"})

    # Ran out of simulated events without a valid key or reaching retry limit.
    msg = "No valid choice received. Passing this call to a human agent."
    save_call_response(visit_id, len(events), None, "human")
    update_visit(visit_id, status="human")
    transcript.append({"role": "agent", "text": msg})
    return {
        "choice": "human",
        "agent_message": msg,
        "transcript": transcript,
        "route": "human",
        "reason": "Call ended without valid choice; sent to human.",
    }
