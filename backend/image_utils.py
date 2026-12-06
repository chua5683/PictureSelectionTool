"""Image loading (including iPhone HEIC), EXIF metadata extraction, hashing, and thumbnail generation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image, ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_SUPPORTED = True
except Exception:
    HEIF_SUPPORTED = False

from backend import config

EXIF_TAG_MAP = {v: k for k, v in ExifTags.TAGS.items()}
GPS_TAG_MAP = {v: k for k, v in ExifTags.GPSTAGS.items()}


@dataclass
class ImageMetadata:
    width: int
    height: int
    file_size: int
    taken_at: str | None
    camera_model: str | None
    gps_lat: float | None
    gps_lon: float | None


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_supported_image(filename: str) -> bool:
    return Path(filename).suffix.lower() in config.SUPPORTED_IMAGE_EXTENSIONS


def open_rgb_image(path: Path) -> Image.Image:
    """Open any supported image (including HEIC/HEIF), apply EXIF rotation, and convert to RGB."""
    with Image.open(path) as img:
        transposed = ImageOps.exif_transpose(img)
        return transposed.convert("RGB")


def _ratio_to_float(val: Any) -> float:
    try:
        if hasattr(val, "numerator") and hasattr(val, "denominator"):
            return float(val.numerator) / float(val.denominator or 1)
        if isinstance(val, tuple) and len(val) == 2:
            return float(val[0]) / float(val[1] or 1)
        return float(val)
    except Exception:
        return 0.0


def _dms_to_decimal(dms: Any, ref: str | None) -> float | None:
    try:
        deg = _ratio_to_float(dms[0])
        minute = _ratio_to_float(dms[1])
        sec = _ratio_to_float(dms[2])
        dec = deg + minute / 60.0 + sec / 3600.0
        if ref and str(ref).upper() in ("S", "W"):
            dec = -dec
        return round(dec, 6)
    except Exception:
        return None


def _parse_exif_datetime(raw: Any) -> str | None:
    if not raw:
        return None
    text = str(raw).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M:%S%z"):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.isoformat()
        except ValueError:
            continue
    return None


def extract_metadata(path: Path) -> ImageMetadata:
    """Extract dimensions, EXIF timestamp, camera model, and GPS coordinates."""
    file_size = path.stat().st_size if path.exists() else 0
    width = 0
    height = 0
    taken_at: str | None = None
    camera_model: str | None = None
    gps_lat: float | None = None
    gps_lon: float | None = None

    try:
        with Image.open(path) as img:
            exif = img.getexif()
            transposed = ImageOps.exif_transpose(img)
            width, height = transposed.size

            if exif:
                # DateTimeOriginal (36867) in Exif IFD or DateTime (306) at root
                exif_ifd = exif.get_ifd(0x8769) if hasattr(exif, "get_ifd") else {}
                dt_raw = (
                    exif_ifd.get(36867)
                    or exif_ifd.get(36868)
                    or exif.get(36867)
                    or exif.get(306)
                )
                taken_at = _parse_exif_datetime(dt_raw)

                make = str(exif.get(271) or "").strip()
                model = str(exif.get(272) or "").strip()
                if model:
                    if make and not model.lower().startswith(make.lower()):
                        camera_model = f"{make} {model}".strip()
                    else:
                        camera_model = model

                gps_ifd = exif.get_ifd(0x8825) if hasattr(exif, "get_ifd") else {}
                if gps_ifd:
                    lat_vals = gps_ifd.get(2)
                    lat_ref = gps_ifd.get(1)
                    lon_vals = gps_ifd.get(4)
                    lon_ref = gps_ifd.get(3)
                    if lat_vals and lon_vals:
                        gps_lat = _dms_to_decimal(lat_vals, lat_ref)
                        gps_lon = _dms_to_decimal(lon_vals, lon_ref)
    except Exception:
        pass

    if not taken_at and path.exists():
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        taken_at = mtime.isoformat()

    return ImageMetadata(
        width=width,
        height=height,
        file_size=file_size,
        taken_at=taken_at,
        camera_model=camera_model,
        gps_lat=gps_lat,
        gps_lon=gps_lon,
    )


def generate_thumbnails(source_path: Path, sha256: str) -> tuple[Path, Path]:
    """Generate a fast grid thumbnail (480px) and crisp comparison preview (1600px) in JPEG."""
    config.ensure_directories()
    thumb_path = config.THUMBS_DIR / f"{sha256[:16]}_thumb.jpg"
    preview_path = config.THUMBS_DIR / f"{sha256[:16]}_preview.jpg"

    if thumb_path.exists() and preview_path.exists():
        return thumb_path, preview_path

    img = open_rgb_image(source_path)

    preview = img.copy()
    preview.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    preview.save(preview_path, "JPEG", quality=88, optimize=True)

    thumb = preview.copy()
    thumb.thumbnail((480, 480), Image.Resampling.LANCZOS)
    thumb.save(thumb_path, "JPEG", quality=82, optimize=True)

    return thumb_path, preview_path
