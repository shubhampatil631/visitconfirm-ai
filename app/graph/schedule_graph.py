from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.agents.decision import build_schedule


class ScheduleState(TypedDict, total=False):
    decisions: list[dict]


def build_schedule_graph():
    graph = StateGraph(ScheduleState)
    graph.add_node("schedule", build_schedule)
    graph.set_entry_point("schedule")
    graph.add_edge("schedule", END)
    return graph.compile()
