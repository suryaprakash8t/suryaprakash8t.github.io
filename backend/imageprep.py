"""Validate and prepare uploaded still images."""
import io
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from . import config

Image.MAX_IMAGE_PIXELS = 64_000_000  # decompression-bomb guard
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


class ImageError(ValueError):
    pass


def validate_and_store(content: bytes) -> tuple[Path, int, int]:
    """Verify the bytes are a real PNG/JPEG/WEBP, strip metadata, save a clean PNG. Returns (path, w, h)."""
    if len(content) > config.MAX_IMAGE_BYTES:
        raise ImageError(f"Image must be {config.MAX_IMAGE_BYTES // (1024 * 1024)} MB or smaller.")
    if not content:
        raise ImageError("The image file is empty.")
    try:
        probe = Image.open(io.BytesIO(content))
        fmt = probe.format
        probe.verify()
        img = Image.open(io.BytesIO(content))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ImageError("That file is not a readable image (use PNG, JPG or WebP).") from exc
    if fmt not in ALLOWED_FORMATS:
        raise ImageError("Unsupported image type. Use PNG, JPG or WebP.")
    w, h = img.size
    if min(w, h) < 64:
        raise ImageError("Image is too small (minimum 64 px on each side).")
    if max(w, h) > 8192:
        raise ImageError("Image is too large (maximum 8192 px on each side).")
    path = config.UPLOADS / f"img_{uuid.uuid4().hex[:16]}.png"
    img.save(path, format="PNG")
    return path, w, h


def prepare(path: str | Path, width: int, height: int, mode: str = "cover") -> Image.Image:
    """Resize to exactly width x height without stretching.

    cover   - scale to fill, centre-crop the overflow (default; keeps proportions)
    contain - scale to fit and pad with black bars
    """
    img = Image.open(path).convert("RGB")
    if mode == "contain":
        fitted = ImageOps.contain(img, (width, height), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (width, height), (0, 0, 0))
        canvas.paste(fitted, ((width - fitted.width) // 2, (height - fitted.height) // 2))
        return canvas
    return ImageOps.fit(img, (width, height), Image.Resampling.LANCZOS, centering=(0.5, 0.5))
