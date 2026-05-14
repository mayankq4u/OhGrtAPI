import os
from io import BytesIO

import soundfile as sf
import torch
from kokoro import KPipeline

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
DEFAULT_LANG = os.getenv("KOKORO_DEFAULT_LANG", "a")  # 'a'=US English, 'b'=UK, 'e'=Spanish, 'j'=JP, 'z'=Chinese, …
SAMPLE_RATE = 24000

print(f"Loading Kokoro TTS (default lang={DEFAULT_LANG}) on {DEVICE.upper()}...")
_pipelines: dict[str, KPipeline] = {DEFAULT_LANG: KPipeline(lang_code=DEFAULT_LANG, device=DEVICE)}
print(f"Kokoro TTS loaded on {DEVICE.upper()}")


def _get_pipeline(lang_code: str | None) -> KPipeline:
    code = lang_code or DEFAULT_LANG
    if code not in _pipelines:
        print(f"Lazy-loading Kokoro pipeline for lang={code}")
        _pipelines[code] = KPipeline(lang_code=code, device=DEVICE)
    return _pipelines[code]


def generate_audio(text: str, voice: str = "af_heart", speed: float = 1.0, lang_code: str | None = None) -> BytesIO:
    pipe = _get_pipeline(lang_code)
    generator = pipe(text, voice=voice, speed=speed)

    audio_chunks = [audio for _, _, audio in generator]
    waveform = torch.cat(audio_chunks).cpu().numpy()

    buffer = BytesIO()
    sf.write(buffer, waveform, samplerate=SAMPLE_RATE, format="WAV")
    buffer.seek(0)
    return buffer
