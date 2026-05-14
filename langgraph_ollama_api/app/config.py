import os

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
TEMPERATURE = float(os.getenv("OLLAMA_TEMPERATURE", "0"))
# Bind tools only when there's something meaningful to call. With just `get_current_time`
# both Llama 3.1 and 3.2 over-trigger it on unrelated questions.
ENABLE_TOOLS = os.getenv("ENABLE_TOOLS", "false").lower() in ("1", "true", "yes")
