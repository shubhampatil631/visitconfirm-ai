import logging

from langchain_core.prompts import ChatPromptTemplate

from app.agents.decision import get_free_slots
from app.db.postgres import save_call_response, set_customer_dnd, update_visit
from app.graph.state import CallState
from app.llm import get_structured_llm
from app.models import CustomerReply
from app.rag.retriever import answer_question

logger = logging.getLogger(__name__)

EXTRACT_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You extract structured data from a home-appliance repair customer's reply "
            "in English, Hindi, or Hinglish.\n"
            "Rules:\n"
            "- Allowed time slots: '10-12', '12-14', '14-16', '16-18'.\n"
            "- Always map 'after lunch' or 'afternoon' to slot='14-16', even when tentative "
            "(e.g. 'after lunch, maybe' -> slot='14-16', slot_certainty='tentative').\n"
            "- If the customer uses uncertain words like 'maybe', 'probably', 'shayad', "
            "or doesn't commit, set slot_certainty='tentative'.\n"
            "- If the customer mentions burning smell, smoke, sparks, shock, or fire risk, "
            "set urgent=true.\n"
            "- If the customer says 'do not call me again', 'stop calling', or 'mat call karo', "
            "set opt_out=true and intent='opt_out'.\n"
            "- If the customer says they will not be home or wants to call off a confirmed visit, "
            "set intent='cancel' or 'unclear' (never 'confirm').\n"
            "- Put any customer question verbatim in 'question'.",
        ),
        (
            "human",
            "Appliance: {appliance}\n"
            "Current slot: {current_slot}\n"
            "Menu choice so far: {choice}\n"
            "Customer reply: {reply}",
        ),
    ]
)


def extract_reply(
    reply: str, appliance: str, current_slot: str, choice: str
) -> CustomerReply:
    chain = EXTRACT_PROMPT | get_structured_llm(CustomerReply)
    return chain.invoke(
        {
            "appliance": appliance,
            "current_slot": current_slot,
            "choice": choice,
            "reply": reply,
        }
    )


def detail_node(state: CallState) -> dict:
    replies = state.get("customer_replies") or []
    idx = state.get("reply_index", 0)
    transcript = list(state.get("transcript") or [])
    asked = state.get("asked_clarification", False)
    visit_id = state["visit_id"]
    customer_id = state["customer_id"]

    if idx >= len(replies):
        msg = "Could not get clear details from the customer. Passing to a human agent."
        update_visit(visit_id, status="human")
        save_call_response(visit_id, idx + 1, None, "human")
        transcript.append({"role": "agent", "text": msg})
        return {
            "reply_index": idx,
            "agent_message": msg,
            "transcript": transcript,
            "route": "human",
            "reason": "Missing customer reply after clarification; sent to human.",
        }

    reply_text = replies[idx]
    transcript.append({"role": "customer", "text": reply_text})

    try:
        parsed = extract_reply(
            reply=reply_text,
            appliance=state["appliance"],
            current_slot=state["current_slot"],
            choice=state.get("choice", ""),
        )
    except Exception as exc:
        # Both Groq and Gemini failed: never guess intent, hand off to a human.
        logger.error("LLM extraction failed for visit %s: %s", visit_id, type(exc).__name__)
        msg = "Sorry, I am having trouble understanding right now. Connecting you to a human agent."
        update_visit(visit_id, status="human")
        save_call_response(visit_id, idx + 1, None, "human", raw_reply=reply_text)
        transcript.append({"role": "agent", "text": msg})
        return {
            "reply_index": idx + 1,
            "extracted": None,
            "agent_message": msg,
            "transcript": transcript,
            "route": "human",
            "reason": f"Both LLM providers failed ({type(exc).__name__}); sent to human.",
            "error": str(exc),
        }

    data = parsed.model_dump()

    # Check urgent safety hazards and opt-out before anything else.
    if parsed.urgent:
        msg = (
            "Please switch off the appliance immediately if it is safe to do so. "
            "I am escalating this to a human agent right away."
        )
        save_call_response(visit_id, idx + 1, None, "human", reply_text, parsed.language)
        update_visit(visit_id, status="human", problem=parsed.problem, landmark=parsed.landmark)
        transcript.append({"role": "agent", "text": msg})
        return {
            "reply_index": idx + 1,
            "extracted": data,
            "agent_message": msg,
            "transcript": transcript,
            "route": "human",
            "reason": "Urgent safety issue reported; escalated to human.",
        }

    if parsed.opt_out:
        msg = "Understood. I have marked you as Do Not Call and stopped further calls."
        set_customer_dnd(customer_id)
        save_call_response(visit_id, idx + 1, None, "dnd", reply_text, parsed.language)
        update_visit(visit_id, status="dnd")
        transcript.append({"role": "agent", "text": msg})
        return {
            "reply_index": idx + 1,
            "extracted": data,
            "agent_message": msg,
            "transcript": transcript,
            "route": "dnd",
            "reason": "Customer opted out (DND set); human should review the visit.",
        }

    # Customer asked a question (e.g. "How much will the repair cost?").
    if parsed.question:
        rag = answer_question(parsed.question)
        if not rag.answerable:
            fee_note = rag.answer or "The total repair cost is not listed in our price list."
            msg = f"{fee_note} I am passing this to a human agent to confirm."
            save_call_response(visit_id, idx + 1, None, "human", reply_text, parsed.language)
            update_visit(
                visit_id, status="human", problem=parsed.problem, landmark=parsed.landmark
            )
            transcript.append({"role": "agent", "text": msg})
            return {
                "reply_index": idx + 1,
                "extracted": data,
                "agent_message": msg,
                "transcript": transcript,
                "route": "human",
                "reason": "Question not fully answerable from FAQ/price list; sent to human.",
            }
        transcript.append({"role": "agent", "text": rag.answer})

    # Confirmed via keypress 1 but reply contradicts it (e.g. "I will not be home").
    if state.get("choice") == "confirmed" and parsed.intent in ("cancel", "unclear"):
        if not asked and idx + 1 < len(replies):
            msg = "It sounds like you won't be home. Would you like to cancel or reschedule?"
            save_call_response(visit_id, idx + 1, None, "confirmed", reply_text, parsed.language)
            transcript.append({"role": "agent", "text": msg})
            return {
                "reply_index": idx + 1,
                "extracted": data,
                "asked_clarification": True,
                "agent_message": msg,
                "transcript": transcript,
                "route": "detail",
            }
        msg = "Since your availability is unclear, I am passing this visit to a human agent."
        save_call_response(visit_id, idx + 1, None, "human", reply_text, parsed.language)
        update_visit(visit_id, status="human", problem=parsed.problem, landmark=parsed.landmark)
        transcript.append({"role": "agent", "text": msg})
        return {
            "reply_index": idx + 1,
            "extracted": data,
            "agent_message": msg,
            "transcript": transcript,
            "route": "human",
            "reason": "Confirmed via keypress but reply conflicted or remained unclear.",
        }

    # Tentative slot (or still unconfirmed after clarification): keep preference, else hand off to human.
    if parsed.slot_certainty == "tentative" or (
        asked and parsed.slot_certainty != "confirmed" and state.get("choice") == "reschedule"
    ):
        prev_extracted = state.get("extracted") or {}
        if not data.get("slot") and prev_extracted.get("slot"):
            data["slot"] = prev_extracted["slot"]
            if data.get("slot_certainty") == "none" and prev_extracted.get("slot_certainty") == "tentative":
                data["slot_certainty"] = "tentative"
        if data.get("intent") == "unclear" and prev_extracted.get("intent") == "reschedule":
            data["intent"] = "reschedule"
        if not asked and idx + 1 < len(replies):
            msg = (
                f"Just to confirm, should we book the {data.get('slot') or 'afternoon'} slot? "
                "Please reply with a confirmed time slot."
            )
            save_call_response(
                visit_id, idx + 1, None, state.get("choice", "reschedule"), reply_text, parsed.language
            )
            transcript.append({"role": "agent", "text": msg})
            return {
                "reply_index": idx + 1,
                "extracted": data,
                "asked_clarification": True,
                "agent_message": msg,
                "transcript": transcript,
                "route": "detail",
            }
        msg = "Since the time slot is still tentative, I am passing this visit to a human agent."
        save_call_response(visit_id, idx + 1, None, "human", reply_text, parsed.language)
        update_visit(
            visit_id,
            status="human",
            problem=parsed.problem,
            landmark=parsed.landmark,
            slot=data.get("slot"),
        )
        transcript.append({"role": "agent", "text": msg})
        return {
            "reply_index": idx + 1,
            "extracted": data,
            "agent_message": msg,
            "transcript": transcript,
            "route": "human",
            "reason": "Preferred slot remained tentative after clarification; sent to human.",
        }

    final_status = "reschedule" if parsed.intent == "reschedule" else state.get("choice", "confirmed")
    if final_status == "cancel":
        final_status = "cancelled"
    chosen_slot = parsed.slot or state["current_slot"]

    # Case 5: requested reschedule slot is already full (3/3 technicians booked).
    if final_status == "reschedule" and parsed.slot:
        free_slots = get_free_slots()
        if parsed.slot not in free_slots:
            options = ", ".join(free_slots) if free_slots else "none tomorrow"
            msg = (
                f"Sorry, the {parsed.slot} slot is already full. "
                f"Available slots are: {options}. Passing to a human agent to confirm."
            )
            save_call_response(visit_id, idx + 1, None, "human", reply_text, parsed.language)
            update_visit(
                visit_id, status="human", problem=parsed.problem, landmark=parsed.landmark
            )
            transcript.append({"role": "agent", "text": msg})
            return {
                "reply_index": idx + 1,
                "extracted": data,
                "agent_message": msg,
                "transcript": transcript,
                "route": "human",
                "reason": f"Requested slot {parsed.slot} is full; offered {options}.",
            }

    save_call_response(visit_id, idx + 1, None, final_status, reply_text, parsed.language)
    update_visit(
        visit_id,
        status=final_status,
        problem=parsed.problem,
        landmark=parsed.landmark,
        slot=chosen_slot,
    )
    msg = f"Got it. Your visit is marked {final_status} for slot {chosen_slot}."
    transcript.append({"role": "agent", "text": msg})
    return {
        "reply_index": idx + 1,
        "extracted": data,
        "agent_message": msg,
        "transcript": transcript,
        "route": "cancelled" if final_status == "cancelled" else "done",
        "reason": f"Visit {final_status} with extracted details for slot {chosen_slot}.",
    }
