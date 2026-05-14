import threading
from io import BytesIO
from typing import Optional

import torch
from diffusers import DPMSolverMultistepScheduler, StableDiffusionPipeline
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

app = FastAPI()


class Request(BaseModel):
    prompt: str
    negative_prompt: Optional[str] = Field(
        default="blurry, low quality, distorted, deformed, watermark, text, signature",
        description="What you don't want in the image. Big quality bump for SD 1.5.",
    )
    steps: int = Field(default=25, ge=1, le=100)
    guidance_scale: float = Field(default=7.5, ge=1.0, le=20.0)
    width: int = Field(default=512, ge=256, le=768)
    height: int = Field(default=512, ge=256, le=768)
    seed: Optional[int] = Field(default=None, description="Set for reproducible output")


def get_device():
    if torch.cuda.is_available():
        major, minor = torch.cuda.get_device_capability(0)
        print(f"Detected GPU capability: sm_{major}{minor} ({torch.cuda.get_device_name(0)})")
        return "cuda"
    print("CUDA not available, using CPU")
    return "cpu"


print("Loading Stable Diffusion 1.5...")

device = get_device()
dtype = torch.float16 if device == "cuda" else torch.float32

pipe = StableDiffusionPipeline.from_pretrained(
    "runwayml/stable-diffusion-v1-5",
    torch_dtype=dtype,
)
# DPMSolverMultistep converges in ~20-30 steps with sharper detail than the default PNDM scheduler
pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config)
pipe = pipe.to(device)
pipe.enable_attention_slicing()

print(f"Model loaded on {device.upper()} (dtype={dtype}); scheduler={type(pipe.scheduler).__name__}")

# SD pipeline keeps mutable state (scheduler step counter, etc.) across calls;
# concurrent invocations corrupt each other. Serialize at the process level.
_pipe_lock = threading.Lock()


@app.get("/")
def root():
    return {
        "status": "running",
        "device": device,
        "dtype": str(dtype),
        "gpu": torch.cuda.get_device_name(0) if device == "cuda" else None,
        "scheduler": type(pipe.scheduler).__name__,
    }


@app.post("/generate")
def generate(req: Request):
    generator = None
    if req.seed is not None:
        generator = torch.Generator(device=device).manual_seed(int(req.seed))

    try:
        with _pipe_lock, torch.no_grad():
            result = pipe(
                req.prompt,
                negative_prompt=req.negative_prompt,
                num_inference_steps=req.steps,
                guidance_scale=req.guidance_scale,
                width=req.width,
                height=req.height,
                generator=generator,
            )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"image generation failed: {e}")

    image = result.images[0]

    buffer = BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)

    return StreamingResponse(buffer, media_type="image/png")
