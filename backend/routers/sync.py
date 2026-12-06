"""iPhone Wi-Fi sync, iOS Shortcut upload, Mac folder import, Apple Photos, USB iPhone, and demo seed endpoints."""

from __future__ import annotations

import base64
import io
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import qrcode
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from PIL import Image, ImageDraw, ImageFilter
from pydantic import BaseModel

from backend import config
from backend.database import db_session
from backend.sync_service import (
    detect_usb_iphones,
    import_from_apple_photos,
    import_from_usb_iphone,
    import_local_folder,
    ingest_photo_bytes,
    list_apple_photos_albums,
    rebuild_trip_groups,
    record_sync_log,
)

router = APIRouter(prefix="/api/sync", tags=["sync"])


class CheckHashesRequest(BaseModel):
    trip_id: int
    hashes: list[str]


class ImportFolderRequest(BaseModel):
    trip_id: int
    folder_path: str
    recursive: bool = True


class ApplePhotosImportRequest(BaseModel):
    trip_id: int
    album_name: str | None = None
    limit: int = 80


class UsbImportRequest(BaseModel):
    trip_id: int
    device_name: str | None = None
    limit: int = 80


def _make_qr_data_uri(url: str) -> str:
    qr = qrcode.QRCode(version=None, box_size=8, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


@router.get("/info")
def get_sync_info(request: Request, trip_id: int = Query(default=1)) -> dict[str, Any]:
    """Return LAN IP, iPhone QR code URL, pairing token, and iOS Shortcut instructions."""
    local_ip = config.get_local_ip()
    port = request.url.port or config.DEFAULT_PORT
    token = config.get_or_create_sync_token()

    lan_base = f"http://{local_ip}:{port}"
    mobile_url = f"{lan_base}/?mode=mobile&trip={trip_id}&token={token}"
    shortcut_endpoint = f"{lan_base}/api/sync/upload"

    return {
        "local_ip": local_ip,
        "port": port,
        "lan_base_url": lan_base,
        "mobile_sync_url": mobile_url,
        "shortcut_upload_url": shortcut_endpoint,
        "sync_token": token,
        "qr_code_data_uri": _make_qr_data_uri(mobile_url),
        "shortcut_steps": [
            "Open the Apple Shortcuts app on your iPhone and tap '+' to create a new Shortcut.",
            "Add action: 'Select Photos' (enable 'Select Multiple') or 'Find Photos' (e.g., Date Taken is in the last 7 days).",
            f"Add action: 'Get Contents of URL' -> URL: {shortcut_endpoint}",
            "Set Method = POST, Request Body = Form.",
            f"Add Form fields: trip_id = {trip_id}, token = {token}, device_name = iPhone, source_type = shortcut, files = Photos (from step 2).",
            "Run the Shortcut anytime on home Wi-Fi — duplicates are automatically skipped!",
        ],
    }


@router.post("/check-hashes")
def check_existing_hashes(req: CheckHashesRequest) -> dict[str, Any]:
    """Let iPhone / web uploader skip uploading bytes for photos already synced to this Mac."""
    if not req.hashes:
        return {"existing": []}
    with db_session() as conn:
        placeholders = ",".join("?" for _ in req.hashes)
        rows = conn.execute(
            f"SELECT sha256 FROM photos WHERE trip_id = ? AND sha256 IN ({placeholders})",
            [req.trip_id, *req.hashes],
        ).fetchall()
        return {"existing": [r["sha256"] for r in rows]}


@router.post("/upload")
async def upload_photos(
    files: list[UploadFile] = File(...),
    trip_id: int = Form(default=1),
    device_name: str = Form(default="iPhone"),
    source_type: str = Form(default="wifi"),
    token: str | None = Form(default=None),
    auto_group: bool = Form(default=True),
) -> dict[str, Any]:
    """Receive one or many photos over Wi-Fi from iPhone Safari, iOS Shortcut, or desktop drag-and-drop."""
    # Validate pairing token when supplied via shortcut/mobile (allow omitted on local desktop)
    expected_token = config.get_or_create_sync_token()
    if token is not None and token != "" and token != expected_token:
        raise HTTPException(status_code=403, detail="Invalid sync token")

    imported = 0
    duplicates = 0
    failed = 0
    results: list[dict[str, Any]] = []

    with db_session() as conn:
        trip = conn.execute("SELECT id FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not trip:
            raise HTTPException(status_code=404, detail=f"Trip {trip_id} not found")

        for upload in files:
            fname = upload.filename or "photo.jpg"
            try:
                raw = await upload.read()
                if not raw:
                    failed += 1
                    continue
                res = ingest_photo_bytes(
                    conn=conn,
                    trip_id=trip_id,
                    original_filename=fname,
                    raw_bytes=raw,
                    source_type=source_type,
                )
                results.append(res)
                if res["status"] == "imported":
                    imported += 1
                elif res["status"] == "duplicate":
                    duplicates += 1
                else:
                    failed += 1
            except Exception as exc:
                failed += 1
                results.append({"status": "error", "filename": fname, "error": str(exc)})

        record_sync_log(
            conn,
            trip_id=trip_id,
            source_type=source_type,
            device_name=device_name,
            total_files=len(files),
            imported_files=imported,
            skipped_duplicates=duplicates,
            failed_files=failed,
            details=f"Uploaded {imported} new, {duplicates} skipped duplicates",
        )

        grouping = rebuild_trip_groups(conn, trip_id, preserve_reviewed=True) if (auto_group and imported > 0) else None

    return {
        "trip_id": trip_id,
        "total_received": len(files),
        "imported": imported,
        "skipped_duplicates": duplicates,
        "failed": failed,
        "grouping": grouping,
        "results": results,
    }


@router.get("/browse-folders")
def browse_mac_folders(path: str | None = Query(default=None)) -> dict[str, Any]:
    """List quick-access Mac photo folders or subdirectories to make Mac folder import effortless."""
    home = Path.home()
    if not path:
        quick = []
        for candidate in [
            home / "Pictures",
            home / "Desktop",
            home / "Downloads",
            home / "Documents",
            config.CURATED_DIR,
        ]:
            try:
                if candidate.exists() and candidate.is_dir():
                    quick.append({"name": candidate.name, "path": str(candidate)})
            except OSError:
                continue
        return {"current": str(home), "parent": None, "folders": quick}

    target = Path(path).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found")
    # Restrict browsing to user's home directory
    if not str(target).startswith(str(home.resolve())):
        raise HTTPException(status_code=403, detail="Browsing is restricted to your home directory")

    subdirs = []
    try:
        for child in sorted(target.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                subdirs.append({"name": child.name, "path": str(child)})
    except PermissionError:
        pass

    parent = str(target.parent) if target != home.resolve() else None
    return {"current": str(target), "parent": parent, "folders": subdirs[:60]}


@router.post("/import-folder")
def api_import_folder(req: ImportFolderRequest) -> dict[str, Any]:
    with db_session() as conn:
        trip = conn.execute("SELECT id FROM trips WHERE id = ?", (req.trip_id,)).fetchone()
        if not trip:
            raise HTTPException(status_code=404, detail="Trip not found")
        try:
            return import_local_folder(conn, req.trip_id, req.folder_path, recursive=req.recursive)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/apple-photos/albums")
def api_apple_photos_albums() -> dict[str, Any]:
    return list_apple_photos_albums()


@router.post("/apple-photos/import")
def api_apple_photos_import(req: ApplePhotosImportRequest) -> dict[str, Any]:
    with db_session() as conn:
        trip = conn.execute("SELECT id FROM trips WHERE id = ?", (req.trip_id,)).fetchone()
        if not trip:
            raise HTTPException(status_code=404, detail="Trip not found")
        try:
            return import_from_apple_photos(conn, req.trip_id, album_name=req.album_name, limit=req.limit)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/usb/devices")
def api_usb_devices() -> dict[str, Any]:
    return detect_usb_iphones()


@router.post("/usb/import")
def api_usb_import(req: UsbImportRequest) -> dict[str, Any]:
    with db_session() as conn:
        trip = conn.execute("SELECT id FROM trips WHERE id = ?", (req.trip_id,)).fetchone()
        if not trip:
            raise HTTPException(status_code=404, detail="Trip not found")
        try:
            return import_from_usb_iphone(conn, req.trip_id, device_name=req.device_name, limit=req.limit)
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/history")
def get_sync_history(trip_id: int | None = Query(default=None), limit: int = Query(default=25, le=100)) -> list[dict[str, Any]]:
    with db_session() as conn:
        if trip_id is not None:
            rows = conn.execute(
                "SELECT * FROM sync_log WHERE trip_id = ? ORDER BY id DESC LIMIT ?",
                (trip_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM sync_log ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


def _render_scene_sunset(brightness_shift: float = 1.0, blur_radius: float = 0.0, seed: int = 1) -> bytes:
    """Create a realistic synthetic travel landscape burst photo with controlled quality differences."""
    w, h = 960, 640
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]

    # Golden-hour sky gradient + sea reflection
    r = np.clip((250 * (1 - 0.55 * y) + 45 * np.exp(-((x - 0.66) ** 2 + (y - 0.34) ** 2) / 0.03)) * brightness_shift, 0, 255)
    g = np.clip((155 * (1 - 0.45 * y) + 75 * np.exp(-((x - 0.66) ** 2 + (y - 0.34) ** 2) / 0.025)) * brightness_shift, 0, 255)
    b = np.broadcast_to(np.clip((115 + 95 * y) * brightness_shift, 0, 255), (h, w))
    arr = np.stack([r, g, b], axis=-1).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Mountain silhouettes & architecture on rule of thirds
    draw.polygon([(0, 440), (190, 270), (380, 380), (570, 250), (790, 390), (960, 300), (960, 440)], fill=(38, 44, 68))
    draw.rectangle([(0, 440), (960, 640)], fill=(28, 52, 82))
    # Crisp architectural tower / lighthouse near right third
    draw.rectangle([(620, 240), (656, 440)], fill=(235, 232, 224))
    draw.polygon([(612, 240), (638, 195), (664, 240)], fill=(185, 58, 48))
    for wy in range(260, 430, 24):
        draw.rectangle([(631, wy), (645, wy + 12)], fill=(40, 50, 75))
    # Sun & shimmer lines on water
    draw.ellipse([(275, 165), (355, 245)], fill=(255, 236, 178))
    rng = np.random.default_rng(seed)
    for _ in range(90):
        rx = int(rng.integers(140, 520))
        ry = int(rng.integers(455, 625))
        rw = int(rng.integers(18, 70))
        draw.line([(rx, ry), (rx + rw, ry)], fill=(255, 208, 138), width=2)

    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _render_scene_street(contrast_boost: float = 1.0, blur_radius: float = 0.0, crop_shift: int = 0) -> bytes:
    """Create a synthetic European street / cafe travel burst shot."""
    w, h = 960, 640
    img = Image.new("RGB", (w, h), (132, 184, 232))
    draw = ImageDraw.Draw(img)

    # Cobblestone street
    draw.rectangle([(0, 430), (w, h)], fill=(120, 114, 108))
    for y in range(440, h, 18):
        for x in range(0, w, 34):
            shade = 100 + ((x + y) % 35)
            draw.rectangle([(x + (y % 12), y), (x + 28 + (y % 12), y + 12)], fill=(shade, shade - 4, shade - 8))

    # Colorful buildings along the street
    colors = [(222, 132, 92), (235, 198, 108), (118, 176, 152), (196, 112, 128)]
    for i, col in enumerate(colors):
        x0 = 40 + i * 225 + crop_shift
        draw.rectangle([(x0, 140 + (i % 2) * 28), (x0 + 210, 435)], fill=col, outline=(60, 52, 48), width=3)
        for row in range(3):
            for c in range(3):
                wx = x0 + 24 + c * 60
                wy = 175 + (i % 2) * 28 + row * 72
                draw.rectangle([(wx, wy), (wx + 38, wy + 48)], fill=(45, 62, 84), outline=(245, 240, 230), width=3)

    if contrast_boost != 1.0:
        arr = np.array(img, dtype=np.float32)
        arr = np.clip((arr - 128.0) * contrast_boost + 128.0, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr)

    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _render_scene_forest() -> bytes:
    """Create a unique single scenic mountain forest shot."""
    w, h = 960, 640
    img = Image.new("RGB", (w, h), (168, 212, 240))
    draw = ImageDraw.Draw(img)
    draw.polygon([(0, 480), (260, 170), (520, 480)], fill=(76, 112, 96))
    draw.polygon([(360, 480), (660, 130), (960, 480)], fill=(60, 96, 84))
    draw.polygon([(205, 236), (260, 170), (315, 236)], fill=(242, 246, 250))
    draw.polygon([(590, 210), (660, 130), (730, 210)], fill=(242, 246, 250))
    draw.rectangle([(0, 480), (w, h)], fill=(42, 92, 62))
    for tx in range(40, 940, 58):
        draw.polygon([(tx, 540), (tx + 24, 410 + (tx % 45)), (tx + 48, 540)], fill=(24, 68, 44))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


@router.post("/seed-demo")
def seed_demo_travel_photos(trip_id: int = Query(default=1)) -> dict[str, Any]:
    """Generate a set of realistic sample travel burst shots so the user can try culling immediately."""
    samples = [
        ("IMG_4801_sunset_sharp.jpg", _render_scene_sunset(brightness_shift=1.0, blur_radius=0.0, seed=1)),
        ("IMG_4802_sunset_blurry.jpg", _render_scene_sunset(brightness_shift=0.98, blur_radius=3.2, seed=2)),
        ("IMG_4803_sunset_dark.jpg", _render_scene_sunset(brightness_shift=0.42, blur_radius=1.0, seed=3)),
        ("IMG_4810_cafe_crisp.jpg", _render_scene_street(contrast_boost=1.12, blur_radius=0.0, crop_shift=0)),
        ("IMG_4811_cafe_shaky.jpg", _render_scene_street(contrast_boost=0.85, blur_radius=2.8, crop_shift=6)),
        ("IMG_4812_cafe_flat.jpg", _render_scene_street(contrast_boost=0.45, blur_radius=0.8, crop_shift=-4)),
        ("IMG_4825_alpine_peak.jpg", _render_scene_forest()),
    ]

    with db_session() as conn:
        trip = conn.execute("SELECT id FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not trip:
            raise HTTPException(status_code=404, detail="Trip not found")

        base_time = datetime.now(timezone.utc) - timedelta(hours=3)
        offsets = [0, 3, 6, 180, 182, 185, 620]

        imported = 0
        duplicates = 0
        for (fname, raw_bytes), sec_offset in zip(samples, offsets):
            res = ingest_photo_bytes(conn, trip_id, fname, raw_bytes, source_type="demo")
            if res["status"] == "imported":
                imported += 1
                ts = (base_time + timedelta(seconds=sec_offset)).isoformat()
                conn.execute(
                    "UPDATE photos SET taken_at = ?, camera_model = 'iPhone 16 Pro' WHERE id = ?",
                    (ts, res["photo_id"]),
                )
            elif res["status"] == "duplicate":
                duplicates += 1

        record_sync_log(
            conn,
            trip_id=trip_id,
            source_type="demo",
            device_name="Sample Travel Roll",
            total_files=len(samples),
            imported_files=imported,
            skipped_duplicates=duplicates,
            failed_files=0,
            details="Loaded sample travel burst photos",
        )
        grouping = rebuild_trip_groups(conn, trip_id, preserve_reviewed=True)

    return {
        "trip_id": trip_id,
        "imported": imported,
        "skipped_duplicates": duplicates,
        "grouping": grouping,
    }
