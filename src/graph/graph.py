"""The Jarvis graph: nodes plus the edges that connect them."""
from langgraph.graph import END, START, StateGraph

from graph.paste import paste
from graph.router import router
from graph.state import JarvisState


def build_graph():
    """Builds the graph. Nodes are added here, edges decide the order they run in."""
    builder = StateGraph(JarvisState)
    builder.add_node("router", router)
    builder.add_node("paste", paste)
    builder.add_edge(START, "router")
    builder.add_edge("router", "paste")
    builder.add_edge("paste", END)
    return builder.compile()
