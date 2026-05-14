from langchain_ollama import ChatOllama
from app.config import ENABLE_TOOLS, OLLAMA_BASE_URL, OLLAMA_MODEL, TEMPERATURE
from app.tools import TOOLS


def get_llm():
    llm = ChatOllama(
        model=OLLAMA_MODEL,
        temperature=TEMPERATURE,
        base_url=OLLAMA_BASE_URL,
    )
    if ENABLE_TOOLS:
        llm = llm.bind_tools(TOOLS)
    return llm
