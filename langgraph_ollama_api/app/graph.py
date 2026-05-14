from typing import Annotated, TypedDict
from langchain_core.messages import BaseMessage, SystemMessage
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

from app.tools import TOOLS
from app.llm import get_llm

SYSTEM_PROMPT = (
    "You are a concise, helpful assistant. Answer the user's question directly. "
    "Only call a tool if the question explicitly requires one (e.g. asks for the "
    "current time). Do not call tools for general knowledge questions."
)


class State(TypedDict):
    messages: Annotated[list[BaseMessage], "conversation"]

llm = get_llm()
tool_node = ToolNode(TOOLS)


def call_model(state: State):
    msgs = state["messages"]
    if not msgs or not isinstance(msgs[0], SystemMessage):
        msgs = [SystemMessage(content=SYSTEM_PROMPT)] + list(msgs)
    response = llm.invoke(msgs)
    return {"messages": [response]}

def should_continue(state: State):
    last_message = state["messages"][-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return END

# Graph
def build_graph():
    workflow = StateGraph(State)

    workflow.add_node("agent", call_model)
    workflow.add_node("tools", tool_node)

    workflow.set_entry_point("agent")

    workflow.add_conditional_edges(
        "agent",
        should_continue,
    )

    workflow.add_edge("tools", "agent")

    return workflow.compile()