from typing import Optional

from pydantic import BaseModel, Field, field_validator

VALID_LANG_CODES = {"a", "b", "e", "f", "h", "i", "j", "p", "r", "z"}


class TTSRequest(BaseModel):
    text: str
    voice: str = Field(default="af_heart", description="Kokoro voice id (e.g. af_heart, af_bella, am_adam, bf_emma)")
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    lang_code: Optional[str] = Field(
        default=None,
        description="Override pipeline language. None = use server default. Valid: a=en-US, b=en-GB, e=es, f=fr, h=hi, i=it, j=ja, p=pt-BR, r=ru, z=zh",
    )

    @field_validator("lang_code")
    @classmethod
    def validate_lang_code(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in VALID_LANG_CODES:
            raise ValueError(f"Invalid lang_code '{v}'. Must be one of: {sorted(VALID_LANG_CODES)}")
        return v
