import torch
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from app.schemas import TTSRequest
from app.tts import generate_audio

app = FastAPI(title="Kokoro TTS API")

@app.get("/")
def root():
    cuda = torch.cuda.is_available()
    return {
        "message": "Kokoro TTS API running",
        "device": "cuda" if cuda else "cpu",
        "gpu": torch.cuda.get_device_name(0) if cuda else None,
    }

@app.post("/tts")
def tts(req: TTSRequest):
    try:
        audio_buffer = generate_audio(
            text=req.text,
            voice=req.voice,
            speed=req.speed,
            lang_code=req.lang_code,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"tts generation failed: {e}")

    return StreamingResponse(
        audio_buffer,
        media_type="audio/wav",
        headers={"Content-Disposition": "attachment; filename=output.wav"},
    )