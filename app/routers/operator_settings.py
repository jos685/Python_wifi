import re
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import current_user
from app.models import Operator, OperatorUser
from app.themes import THEMES
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool


router = APIRouter(prefix="/operator/settings", tags=["operator-settings"])
LOGO_DIR = Path(__file__).resolve().parent.parent / "static" / "logos"
MAX_LOGO = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000



class BrandingIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    brand_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    theme: str | None = None


async def _mine(user: OperatorUser, session: AsyncSession) -> Operator:
    op = await session.get(Operator, user.operator_id)
    if op is None:
        raise HTTPException(404)
    return op


@router.get("")
async def get_settings(user: OperatorUser = Depends(current_user),
                       session: AsyncSession = Depends(get_session)):
    op = await _mine(user, session)
    return {
        "name": op.name, "slug": op.slug, "status": op.status, "logo_url": op.logo_url,
        "brand_color": op.brand_color, "theme": op.theme,
        "themes": [{"key": k, "label": t["label"],
                    "swatch": ["swatch"]}
                   for k, t in THEMES.items()],
    }


@router.patch("")
async def update_settings(data: BrandingIn, user: OperatorUser = Depends(current_user),
                          session: AsyncSession = Depends(get_session)):
    op = await _mine(user, session)
    changes = data.model_dump(exclude_unset=True)
    if "theme" in changes and changes["theme"] not in THEMES:
        raise HTTPException(422, "Unknown theme")
    for field, value in changes.items():
        setattr(op, field, value)
    await session.commit()
    return {"ok": True}


def _make_logo(data: bytes) -> bytes:
    """Decode, shrink to 400px and re-encode as WEBP. Raises ValueError if not a usable image."""
    try:
        with Image.open(BytesIO(data)) as probe:
            if probe.format not in ("PNG", "JPEG", "WEBP"):
                raise ValueError("format")
            if probe.width * probe.height > MAX_PIXELS:
                raise ValueError("pixels")
            probe.verify()
        img = ImageOps.exif_transpose(Image.open(BytesIO(data)))
        img.thumbnail((400, 200))
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        for quality in (85, 70, 55, 40):
            out = BytesIO()
            img.save(out, "WEBP", quality=quality, method=6)
            if out.tell() <= 60 * 1024:
                break
        return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("image") from e


@router.post("/logo")
async def upload_logo(file: UploadFile = File(), user: OperatorUser = Depends(current_user),
                      session: AsyncSession = Depends(get_session)):
    op = await _mine(user, session)
    data = await file.read(MAX_LOGO + 1)
    if len(data) > MAX_LOGO:
        raise HTTPException(413, "Logo too large. The maximum size is 10 MB.")
    try:
        webp = await run_in_threadpool(_make_logo, data)
    except ValueError:
        raise HTTPException(415, "Use a PNG, JPG or WEBP image (not too large in pixels).")

    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    for old in LOGO_DIR.glob(f"{op.id}.*"):
        old.unlink()
    (LOGO_DIR / f"{op.id}.webp").write_bytes(webp)
    op.logo_url = f"/static/logos/{op.id}.webp?v={int(time.time())}"
    await session.commit()
    return {"logo_url": op.logo_url}