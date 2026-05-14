import os
from pathlib import Path

IMAGE_API_URL = os.getenv("IMAGE_API_URL", "http://img-to-text-api:8000")
VOICE_API_URL = os.getenv("VOICE_API_URL", "http://kokoro-tts-api:8000")
TEXT_API_URL = os.getenv("TEXT_API_URL", "http://langgraph-ollama-api:8000")

REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

OUTPUTS_DIR = Path(os.getenv("OUTPUTS_DIR", "/outputs"))
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

# Per-job upper bound; image generation can run long on small GPUs.
JOB_TIMEOUT = int(os.getenv("JOB_TIMEOUT", "600"))

# Per-IP rate limit on protected endpoints. Set to 0 to disable (e.g. for benchmarks).
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "60"))
