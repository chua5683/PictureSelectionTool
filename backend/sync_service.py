"""Photo ingestion, iPhone Wi-Fi sync, local folder import, Apple Photos, and USB iPhone bridge."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from backend import config
from backend.analyzer import analyze_image
from backend.database import utc_now_iso
from backend.grouper import group_similar_photos
from backend.image_utils import (
    compute_sha256_bytes,
    compute_sha256_file,
    extract_metadata,
    generate_thumbnails,
    is_supported_image,
)
from backend.preferences import load_preference_profile, rescore_trip_photos

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
USB_HELPER_SRC = Path(__file__).resolve().parent / "tools" / "iphone_usb_import.swift"
USB_HELPER_BIN = config.DATA_DIR / "bin" / "iphone_usb_import"


def sanitize_name(name: str) -> str:
    cleaned = SAFE_FILENAME_RE.sub("_", name.strip())
    return cleaned[:120] or "photo.jpg"


def ingest_photo_bytes(
    conn: sqlite3.Connection,
    trip_id: int,
    original_filename: str,
    raw_bytes: bytes,
    source_type: str = "wifi",
    source_path: str | None = None,
) -> dict[str, Any]:
    """Ingest a single photo with SHA-256 deduplication, metadata extraction, thumbnails, and CV analysis."""
    if not is_supported_image(original_filename):
        return {"status": "skipped_unsupported", "filename": original_filename}

    sha256 = compute_sha256_bytes(raw_bytes)
    existing = conn.execute(
        "SELECT id, original_filename FROM photos WHERE trip_id = ? AND sha256 = ?",
        (trip_id, sha256),
    ).fetchone()
    if existing:
        return {
            "status": "duplicate",
            "photo_id": int(existing["id"]),
            "sha256": sha256,
            "filename": original_filename,
        }

    config.ensure_directories()
    trip_inbox = config.INBOX_DIR / f"trip_{trip_id}"
    trip_inbox.mkdir(parents=True, exist_ok=True)

    safe_file = sanitize_name(Path(original_filename).name)
    stored_path = trip_inbox / f"{sha256[:12]}_{safe_file}"
    stored_path.write_bytes(raw_bytes)

    return _finalize_ingested_file(
        conn=conn,
        trip_id=trip_id,
        sha256=sha256,
        original_filename=Path(original_filename).name,
        stored_path=stored_path,
        source_type=source_type,
        source_path=source_path,
    )


def ingest_photo_from_disk(
    conn: sqlite3.Connection,
    trip_id: int,
    file_path: Path,
    source_type: str = "folder",
) -> dict[str, Any]:
    """Copy a local image file into the trip inbox and analyze it (non-destructive to source)."""
    if not file_path.is_file() or not is_supported_image(file_path.name):
        return {"status": "skipped_unsupported", "filename": file_path.name}

    sha256 = compute_sha256_file(file_path)
    existing = conn.execute(
        "SELECT id, original_filename FROM photos WHERE trip_id = ? AND sha256 = ?",
        (trip_id, sha256),
    ).fetchone()
    if existing:
        return {
            "status": "duplicate",
            "photo_id": int(existing["id"]),
            "sha256": sha256,
            "filename": file_path.name,
        }

    config.ensure_directories()
    trip_inbox = config.INBOX_DIR / f"trip_{trip_id}"
    trip_inbox.mkdir(parents=True, exist_ok=True)

    safe_file = sanitize_name(file_path.name)
    stored_path = trip_inbox / f"{sha256[:12]}_{safe_file}"
    shutil.copy2(file_path, stored_path)

    return _finalize_ingested_file(
        conn=conn,
        trip_id=trip_id,
        sha256=sha256,
        original_filename=file_path.name,
        stored_path=stored_path,
        source_type=source_type,
        source_path=str(file_path),
    )


def _finalize_ingested_file(
    conn: sqlite3.Connection,
    trip_id: int,
    sha256: str,
    original_filename: str,
    stored_path: Path,
    source_type: str,
    source_path: str | None,
) -> dict[str, Any]:
    meta = extract_metadata(stored_path)
    thumb_path, preview_path = generate_thumbnails(stored_path, sha256)
    analysis = analyze_image(stored_path)

    now = utc_now_iso()
    cursor = conn.execute(
        """
        INSERT INTO photos (
            trip_id, sha256, original_filename, stored_path, source_path, source_type,
            thumb_path, preview_path, file_size, width, height, taken_at, camera_model,
            gps_lat, gps_lon, phash, dhash, color_hist_json, metrics_json, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """,
        (
            trip_id,
            sha256,
            original_filename,
            str(stored_path),
            source_path,
            source_type,
            str(thumb_path),
            str(preview_path),
            meta.file_size,
            meta.width,
            meta.height,
            meta.taken_at,
            meta.camera_model,
            meta.gps_lat,
            meta.gps_lon,
            analysis.phash,
            analysis.dhash,
            json.dumps(analysis.color_hist),
            json.dumps(analysis.metrics),
            now,
        ),
    )
    conn.execute("UPDATE trips SET updated_at = ? WHERE id = ?", (now, trip_id))
    return {
        "status": "imported",
        "photo_id": int(cursor.lastrowid),
        "sha256": sha256,
        "filename": original_filename,
    }


def rebuild_trip_groups(
    conn: sqlite3.Connection,
    trip_id: int,
    similarity_threshold: float | None = None,
    time_window_seconds: int | None = None,
    preserve_reviewed: bool = False,
) -> dict[str, Any]:
    """Re-cluster all active (non-archived) photos in a trip into burst/similar groups and score them."""
    profile = load_preference_profile(conn)
    sim_thresh = similarity_threshold if similarity_threshold is not None else profile["similarity_threshold"]
    time_win = time_window_seconds if time_window_seconds is not None else profile["time_window_seconds"]

    # Record previously user-reviewed selections by photo_id so we can optionally keep them
    reviewed_keeps: set[int] = set()
    if preserve_reviewed:
        rows = conn.execute(
            """
            SELECT p.id FROM photos p
            JOIN photo_groups g ON p.group_id = g.id
            WHERE p.trip_id = ? AND g.reviewed = 1 AND p.status = 'keep'
            """,
            (trip_id,),
        ).fetchall()
        reviewed_keeps = {int(r["id"]) for r in rows}

    # Clear existing groups for this trip
    conn.execute("UPDATE photos SET group_id = NULL WHERE trip_id = ? AND status != 'archived'", (trip_id,))
    conn.execute("DELETE FROM photo_groups WHERE trip_id = ?", (trip_id,))

    active_rows = conn.execute(
        """
        SELECT id, phash, dhash, color_hist_json, taken_at
        FROM photos
        WHERE trip_id = ? AND status != 'archived'
        """,
        (trip_id,),
    ).fetchall()

    photo_dicts = [dict(r) for r in active_rows]
    grouped = group_similar_photos(
        photo_dicts,
        similarity_threshold=sim_thresh,
        time_window_seconds=time_win,
    )

    now = utc_now_iso()
    burst_count = 0
    for grp in grouped:
        if grp["group_type"] == "burst":
            burst_count += 1
        cur = conn.execute(
            """
            INSERT INTO photo_groups (
                trip_id, label, group_type, avg_similarity, taken_start, taken_end, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trip_id,
                grp["label"],
                grp["group_type"],
                grp["avg_similarity"],
                grp["taken_start"],
                grp["taken_end"],
                now,
            ),
        )
        gid = int(cur.lastrowid)
        for pid in grp["photo_ids"]:
            conn.execute("UPDATE photos SET group_id = ? WHERE id = ?", (gid, pid))

        if preserve_reviewed:
            kept_in_group = [pid for pid in grp["photo_ids"] if pid in reviewed_keeps]
            if kept_in_group:
                conn.execute(
                    "UPDATE photo_groups SET reviewed = 1, selected_photo_id = ? WHERE id = ?",
                    (kept_in_group[0], gid),
                )
                for pid in grp["photo_ids"]:
                    st = "keep" if pid in kept_in_group else "reject"
                    conn.execute("UPDATE photos SET status = ? WHERE id = ?", (st, pid))

    rescore_trip_photos(conn, trip_id)
    conn.execute("UPDATE trips SET updated_at = ? WHERE id = ?", (now, trip_id))

    return {
        "total_photos": len(photo_dicts),
        "total_groups": len(grouped),
        "burst_groups": burst_count,
        "single_shots": len(grouped) - burst_count,
    }


def record_sync_log(
    conn: sqlite3.Connection,
    trip_id: int,
    source_type: str,
    device_name: str,
    total_files: int,
    imported_files: int,
    skipped_duplicates: int,
    failed_files: int,
    details: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO sync_log (
            trip_id, source_type, device_name, total_files,
            imported_files, skipped_duplicates, failed_files, details, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            trip_id,
            source_type,
            device_name,
            total_files,
            imported_files,
            skipped_duplicates,
            failed_files,
            details,
            utc_now_iso(),
        ),
    )


def import_local_folder(
    conn: sqlite3.Connection,
    trip_id: int,
    folder_path_str: str,
    recursive: bool = True,
) -> dict[str, Any]:
    """Import photos from a local macOS directory."""
    folder = Path(folder_path_str).expanduser().resolve()
    if not folder.exists() or not folder.is_dir():
        raise ValueError(f"Folder does not exist: {folder}")

    iterator = folder.rglob("*") if recursive else folder.iterdir()
    files = [
        p
        for p in sorted(iterator)
        if p.is_file() and not p.name.startswith(".") and is_supported_image(p.name)
    ]

    imported = 0
    duplicates = 0
    failed = 0
    errors: list[str] = []

    for f in files:
        try:
            res = ingest_photo_from_disk(conn, trip_id, f, source_type="folder")
            if res["status"] == "imported":
                imported += 1
            elif res["status"] == "duplicate":
                duplicates += 1
        except Exception as exc:
            failed += 1
            errors.append(f"{f.name}: {exc}")

    record_sync_log(
        conn,
        trip_id=trip_id,
        source_type="folder",
        device_name=folder.name,
        total_files=len(files),
        imported_files=imported,
        skipped_duplicates=duplicates,
        failed_files=failed,
        details=str(folder),
    )

    group_summary = rebuild_trip_groups(conn, trip_id, preserve_reviewed=True)
    return {
        "source": str(folder),
        "total_found": len(files),
        "imported": imported,
        "skipped_duplicates": duplicates,
        "failed": failed,
        "errors": errors[:10],
        "grouping": group_summary,
    }


def list_apple_photos_albums() -> dict[str, Any]:
    """Query Apple Photos.app for user album names via osascript."""
    script = """
    tell application "Photos"
        set albumList to {}
        repeat with a in albums
            set end of albumList to (name of a) & "|||" & (count of media items of a)
        end repeat
        return albumList
    end tell
    """
    try:
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0:
            return {
                "available": False,
                "albums": [],
                "error": proc.stderr.strip() or "Could not access Apple Photos. Grant Automation permission in System Settings > Privacy & Security.",
            }
        raw = proc.stdout.strip()
        albums: list[dict[str, Any]] = []
        if raw:
            for entry in raw.split(", "):
                if "|||" in entry:
                    name, cnt = entry.rsplit("|||", 1)
                    albums.append({"name": name.strip(), "count": int(cnt.strip() or 0)})
        return {"available": True, "albums": albums, "error": None}
    except Exception as exc:
        return {"available": False, "albums": [], "error": str(exc)}


def import_from_apple_photos(
    conn: sqlite3.Connection,
    trip_id: int,
    album_name: str | None = None,
    limit: int = 80,
) -> dict[str, Any]:
    """Export photos from an Apple Photos album (or recent library items) and ingest them."""
    limit = max(1, min(500, int(limit)))
    with tempfile.TemporaryDirectory(prefix="pst_apple_photos_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        escaped_dir = str(tmp_path).replace('"', '\\"')

        if album_name:
            escaped_album = album_name.replace('"', '\\"')
            script = f'''
            tell application "Photos"
                set targetAlbum to album "{escaped_album}"
                set allItems to media items of targetAlbum
                set maxCount to {limit}
                if (count of allItems) < maxCount then set maxCount to (count of allItems)
                set chosenItems to items 1 thru maxCount of allItems
                export chosenItems to POSIX file "{escaped_dir}" with using originals
            end tell
            '''
        else:
            script = f'''
            tell application "Photos"
                set allItems to media items
                set totalCount to count of allItems
                if totalCount is 0 then return "EMPTY"
                set startIdx to totalCount - {limit} + 1
                if startIdx < 1 then set startIdx to 1
                set chosenItems to items startIdx thru totalCount of allItems
                export chosenItems to POSIX file "{escaped_dir}" with using originals
            end tell
            '''

        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                proc.stderr.strip()
                or "Apple Photos export failed. Ensure Photos.app is open and Automation permission is granted."
            )

        files = [
            p
            for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and not p.name.startswith(".") and is_supported_image(p.name)
        ]

        imported = 0
        duplicates = 0
        failed = 0
        for f in files:
            try:
                res = ingest_photo_from_disk(conn, trip_id, f, source_type="apple_photos")
                if res["status"] == "imported":
                    imported += 1
                elif res["status"] == "duplicate":
                    duplicates += 1
            except Exception:
                failed += 1

        label = f"Apple Photos: {album_name}" if album_name else f"Apple Photos (Recent {limit})"
        record_sync_log(
            conn,
            trip_id=trip_id,
            source_type="apple_photos",
            device_name=label,
            total_files=len(files),
            imported_files=imported,
            skipped_duplicates=duplicates,
            failed_files=failed,
            details=label,
        )
        grouping = rebuild_trip_groups(conn, trip_id, preserve_reviewed=True)
        return {
            "source": label,
            "total_found": len(files),
            "imported": imported,
            "skipped_duplicates": duplicates,
            "failed": failed,
            "grouping": grouping,
        }


def _ensure_usb_helper_compiled() -> Path | None:
    """Compile the tiny native Swift ImageCaptureCore helper on demand for USB iPhone sync."""
    if not USB_HELPER_SRC.exists():
        return None
    if USB_HELPER_BIN.exists() and USB_HELPER_BIN.stat().st_mtime >= USB_HELPER_SRC.stat().st_mtime:
        return USB_HELPER_BIN
    USB_HELPER_BIN.parent.mkdir(parents=True, exist_ok=True)
    cache_dir = config.DATA_DIR / "bin" / "swift_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            "swiftc",
            "-module-cache-path",
            str(cache_dir),
            str(USB_HELPER_SRC),
            "-framework",
            "ImageCaptureCore",
            "-framework",
            "Foundation",
            "-o",
            str(USB_HELPER_BIN),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        return None
    return USB_HELPER_BIN


def detect_usb_iphones() -> dict[str, Any]:
    """Detect USB-connected iPhones/cameras on macOS using ImageCaptureCore."""
    helper = _ensure_usb_helper_compiled()
    if not helper:
        return {
            "available": False,
            "devices": [],
            "message": "USB ImageCapture helper unavailable on this system. Use Wi-Fi Sync or Mac Folder import.",
        }
    try:
        proc = subprocess.run([str(helper), "list"], capture_output=True, text=True, timeout=15)
        if proc.returncode != 0:
            return {"available": True, "devices": [], "message": proc.stderr.strip() or "No USB devices found."}
        data = json.loads(proc.stdout.strip() or "[]")
        return {
            "available": True,
            "devices": data,
            "message": "Connect and unlock your iPhone via USB, then tap 'Trust This Computer' if prompted."
            if not data
            else f"Found {len(data)} connected device(s).",
        }
    except Exception as exc:
        return {"available": False, "devices": [], "message": str(exc)}


def import_from_usb_iphone(
    conn: sqlite3.Connection,
    trip_id: int,
    device_name: str | None = None,
    limit: int = 80,
) -> dict[str, Any]:
    """Download recent photos from a USB-connected iPhone via ImageCaptureCore and ingest them."""
    helper = _ensure_usb_helper_compiled()
    if not helper:
        raise RuntimeError("USB helper could not be compiled on this Mac.")

    with tempfile.TemporaryDirectory(prefix="pst_usb_iphone_") as tmp_dir:
        cmd = [str(helper), "import", tmp_dir, str(max(1, min(500, limit)))]
        if device_name:
            cmd.append(device_name)

        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "USB iPhone import failed. Ensure iPhone is unlocked and trusted.")

        tmp_path = Path(tmp_dir)
        files = [
            p
            for p in sorted(tmp_path.rglob("*"))
            if p.is_file() and not p.name.startswith(".") and is_supported_image(p.name)
        ]

        imported = 0
        duplicates = 0
        failed = 0
        for f in files:
            try:
                res = ingest_photo_from_disk(conn, trip_id, f, source_type="usb")
                if res["status"] == "imported":
                    imported += 1
                elif res["status"] == "duplicate":
                    duplicates += 1
            except Exception:
                failed += 1

        label = device_name or "iPhone (USB)"
        record_sync_log(
            conn,
            trip_id=trip_id,
            source_type="usb",
            device_name=label,
            total_files=len(files),
            imported_files=imported,
            skipped_duplicates=duplicates,
            failed_files=failed,
            details=proc.stdout.strip()[:200],
        )
        grouping = rebuild_trip_groups(conn, trip_id, preserve_reviewed=True)
        return {
            "source": label,
            "total_found": len(files),
            "imported": imported,
            "skipped_duplicates": duplicates,
            "failed": failed,
            "grouping": grouping,
        }
