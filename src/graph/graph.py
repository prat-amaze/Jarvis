"""The Jarvis graph: nodes plus the edges that connect them."""
from langgraph.graph import END, START, StateGraph

from graph.compose import compose
from graph.paste import paste
from graph.router import router
from graph.state import JarvisState


def _after_router(state: JarvisState) -> str:
    """Sends dictation straight to paste and everything else through compose."""
    return "compose" if state.get("route") == "compose" else "paste"


def build_graph():
    """Builds the graph. Nodes are added here, edges decide the order they run in."""
    builder = StateGraph(JarvisState)
    builder.add_node("router", router)
    builder.add_node("compose", compose)
    builder.add_node("paste", paste)
    builder.add_edge(START, "router")
    builder.add_conditional_edges("router", _after_router, ["compose", "paste"])
    builder.add_edge("compose", "paste")
    builder.add_edge("paste", END)
    return builder.compile()
