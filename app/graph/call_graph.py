from langgraph.graph import END, StateGraph

from app.agents.calling import calling_node
from app.agents.detail import detail_node
from app.db.mongo import save_decision_log, save_extraction, save_transcript
from app.graph.state import CallState


def _log_node(state: CallState) -> dict:
    visit_id = state["visit_id"]
    save_transcript(visit_id, state["customer_name"], state.get("transcript") or [])
    if state.get("extracted"):
        save_extraction(visit_id, state["extracted"])
    route = state.get("route", "human")
    # DND cases also require a human check, so log them under route="human".
    log_route = "human" if route == "dnd" else route
    save_decision_log(
        visit_id,
        state["customer_name"],
        log_route,
        state.get("reason", ""),
        details={"error": state.get("error")} if state.get("error") else None,
    )
    return {}


def _route_after_call(state: CallState) -> str:
    if state.get("route") == "detail":
        return "detail"
    return "log"


def _route_after_detail(state: CallState) -> str:
    if state.get("route") == "detail":
        return "detail"
    return "log"


def build_call_graph():
    graph = StateGraph(CallState)
    graph.add_node("call", calling_node)
    graph.add_node("detail", detail_node)
    graph.add_node("log", _log_node)

    graph.set_entry_point("call")
    graph.add_conditional_edges(
        "call",
        _route_after_call,
        {"detail": "detail", "log": "log"},
    )
    graph.add_conditional_edges(
        "detail",
        _route_after_detail,
        {"detail": "detail", "log": "log"},
    )
    graph.add_edge("log", END)
    return graph.compile()
