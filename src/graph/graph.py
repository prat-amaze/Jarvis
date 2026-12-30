"""The Jarvis graph: nodes plus the edges that connect them."""
from langgraph.graph import END, START, StateGraph

from graph.act import act, act_tools, should_continue_act
from graph.compose import compose, should_continue, tool_node
from graph.paste import paste
from graph.router import router
from graph.state import JarvisState


def _after_router(state: JarvisState) -> str:
    """Sends dictation to paste, compose and act to their own nodes."""
    route = state.get("route")
    if route == "compose":
        return "compose"
    if route == "act":
        return "act"
    return "paste"


def build_graph():
    """Builds the graph. Nodes are added here, edges decide the order they run in."""
    builder = StateGraph(JarvisState)
    builder.add_node("router", router)
    builder.add_node("compose", compose)
    builder.add_node("memory_tools", tool_node)
    builder.add_node("act", act)
    builder.add_node("act_tools", act_tools)
    builder.add_node("paste", paste)
    builder.add_edge(START, "router")
    builder.add_conditional_edges("router", _after_router, ["compose", "act", "paste"])
    # Compose types a text answer live as it streams, so by the time it stops
    # asking for tools the answer is already at the cursor. Nothing runs after it.
    builder.add_conditional_edges("compose", should_continue, {"tools": "memory_tools", "end": END})
    builder.add_edge("memory_tools", "compose")
    # act has no TTS yet, so it ends the same way whether it paused on a
    # clarifying question/approval or finished: output sits in state, nothing
    # pastes it.
    builder.add_conditional_edges("act", should_continue_act, {"tools": "act_tools", "end": END})
    builder.add_edge("act_tools", "act")
    builder.add_edge("paste", END)
    return builder.compile()
