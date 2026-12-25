"""The Jarvis graph: nodes plus the edges that connect them."""
from langgraph.graph import END, START, StateGraph

from src.graph.paste import paste
from src.graph.state import JarvisState


def build_graph():
    """Builds the graph. Nodes are added here, edges decide the order they run in."""
    builder = StateGraph(JarvisState)
    builder.add_node("paste", paste)
    builder.add_edge(START, "paste")
    builder.add_edge("paste", END)
    return builder.compile()
