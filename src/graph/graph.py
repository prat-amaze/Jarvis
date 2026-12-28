"""The Jarvis graph: nodes plus the edges that connect them."""
from langgraph.graph import END, START, StateGraph

from graph.compose import compose, finish, should_continue, tool_node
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
    builder.add_node("memory_tools", tool_node)
    builder.add_node("finish", finish)
    builder.add_node("paste", paste)
    builder.add_edge(START, "router")
    builder.add_conditional_edges("router", _after_router, ["compose", "paste"])
    # Compose runs until the model stops asking for tools, then hands over.
    builder.add_conditional_edges("compose", should_continue, {"tools": "memory_tools", "end": "finish"})
    builder.add_edge("memory_tools", "compose")
    builder.add_edge("finish", "paste")
    builder.add_edge("paste", END)
    return builder.compile()
