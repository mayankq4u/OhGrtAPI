from pathlib import Path

from app.config import OUTPUTS_DIR


def save(filename: str, data: bytes) -> Path:
    path = OUTPUTS_DIR / filename
    path.write_bytes(data)
    return path


def path_for(filename: str) -> Path | None:
    p = OUTPUTS_DIR / filename
    if not p.is_file():
        return None
    # Block path traversal
    try:
        p.resolve().relative_to(OUTPUTS_DIR.resolve())
    except ValueError:
        return None
    return p
