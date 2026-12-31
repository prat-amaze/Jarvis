"""The Jarvis graph: nodes plus the edges that connect them."""
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from graph.act import act, act_tools, should_continue_act
from graph.paste import paste
from graph.router import router
from graph.state import JarvisState


def _after_router(state: JarvisState) -> str:
    """Sends dictation to paste; compose and act both run through the act agent."""
    return "paste" if state.get("route") == "dictation" else "act"


def build_graph():
    """Builds the graph. Nodes are added here, edges decide the order they run in."""
    builder = StateGraph(JarvisState)
    builder.add_node("router", router)
    builder.add_node("act", act)
    builder.add_node("act_tools", act_tools)
    builder.add_node("paste", paste)
    builder.add_edge(START, "router")
    builder.add_conditional_edges("router", _after_router, ["act", "paste"])
    # Neither route reaches paste: compose types live while streaming, act speaks via TTS.
    builder.add_conditional_edges("act", should_continue_act, {"tools": "act_tools", "end": END})
    builder.add_edge("act_tools", "act")
    builder.add_edge("paste", END)
    # One in-memory thread per app run: state persists across invokes, gone on restart.
    return builder.compile(checkpointer=InMemorySaver())
