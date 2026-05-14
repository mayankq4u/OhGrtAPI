import httpx

from app.config import IMAGE_API_URL, VOICE_API_URL, TEXT_API_URL


def _client(timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout))


async def call_image(payload: dict, timeout: float = 600.0) -> bytes:
    async with _client(timeout) as c:
        r = await c.post(f"{IMAGE_API_URL}/generate", json=payload)
        r.raise_for_status()
        return r.content


async def call_voice(payload: dict, timeout: float = 300.0) -> bytes:
    async with _client(timeout) as c:
        r = await c.post(f"{VOICE_API_URL}/tts", json=payload)
        r.raise_for_status()
        return r.content


async def call_text(payload: dict, timeout: float = 300.0) -> dict:
    async with _client(timeout) as c:
        r = await c.post(f"{TEXT_API_URL}/chat", json=payload)
        r.raise_for_status()
        return r.json()


async def health(url: str, timeout: float = 5.0) -> dict | None:
    try:
        async with _client(timeout) as c:
            r = await c.get(f"{url}/")
            return r.json() if r.status_code == 200 else None
    except Exception:
        return None
