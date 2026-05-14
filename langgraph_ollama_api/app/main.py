from fastapi import FastAPI
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.graph import build_graph
from app.schemas import ChatRequest, ChatResponse

app = FastAPI(title="LangGraph Ollama API")

graph = build_graph()

@app.get("/")
def root():
    return {"status": "running"}

@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    inputs = {"messages": [HumanMessage(content=req.message)]}

    final_response = ""
    tool_used = False

    for output in graph.stream(inputs, stream_mode="values"):
        for message in output["messages"]:
            if isinstance(message, ToolMessage) or getattr(message, "tool_calls", None):
                tool_used = True
            elif isinstance(message, AIMessage) and message.content:
                final_response = message.content

    return ChatResponse(
        response=final_response,
        tool_used=tool_used
    )