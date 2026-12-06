"""Non-destructive photo organizer: export kept winners to Curated/ and move rejected duplicates to reversible Archive/."""

from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from backend import config
from backend.database import utc_now_iso
from backend.sync_service import rebuild_trip_groups, sanitize_name


def _date_subfolder(taken_at: str | None) -> str:
    if not taken_at:
        return "Undated"
    try:
        dt = datetime.fromisoformat(taken_at.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d")
    except ValueError:
        return "Undated"


def _unique_dest_path(directory: Path, filename: str, sha256: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    return directory / f"{stem}_{sha256[:6]}{suffix}"


def finalize_trip_selections(
    conn: sqlite3.Connection,
    trip_id: int,
    custom_curated_dir: str | None = None,
) -> dict[str, Any]:
    """Non-destructively apply user's keep/reject selections.

    - Kept photos are copied into Curated/<TripName>/<YYYY-MM-DD>/ (originals preserved).
    - Rejected duplicate photos are moved from inbox into Archive/<TripName>/ (reversible!).
    """
    trip = conn.execute("SELECT id, name FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if not trip:
        raise ValueError(f"Trip {trip_id} not found")

    safe_trip = sanitize_name(trip["name"])
    base_curated = Path(custom_curated_dir).expanduser().resolve() if custom_curated_dir else config.CURATED_DIR
    trip_curated_root = base_curated / safe_trip
    trip_archive_root = config.ARCHIVE_DIR / safe_trip
    trip_curated_root.mkdir(parents=True, exist_ok=True)
    trip_archive_root.mkdir(parents=True, exist_ok=True)

    rows = conn.execute(
        "SELECT * FROM photos WHERE trip_id = ? AND status IN ('keep', 'reject')",
        (trip_id,),
    ).fetchall()

    kept_exported = 0
    archived_moved = 0
    saved_bytes = 0
    skipped_missing = 0

    for row in rows:
        stored = Path(row["stored_path"])
        if not stored.exists():
            skipped_missing += 1
            continue

        if row["status"] == "keep":
            existing_curated = Path(row["curated_path"]) if row["curated_path"] else None
            if existing_curated and existing_curated.exists():
                kept_exported += 1
                continue
            day_dir = trip_curated_root / _date_subfolder(row["taken_at"])
            dest = _unique_dest_path(day_dir, row["original_filename"], row["sha256"])
            shutil.copy2(stored, dest)
            conn.execute(
                "UPDATE photos SET curated_path = ? WHERE id = ?",
                (str(dest), row["id"]),
            )
            kept_exported += 1

        elif row["status"] == "reject":
            dest = _unique_dest_path(trip_archive_root, row["original_filename"], row["sha256"])
            shutil.move(str(stored), str(dest))
            saved_bytes += int(row["file_size"] or 0)
            conn.execute(
                """
                UPDATE photos
                SET status = 'archived', archived_path = ?, stored_path = ?
                WHERE id = ?
                """,
                (str(dest), str(dest), row["id"]),
            )
            archived_moved += 1

    now = utc_now_iso()
    conn.execute(
        "UPDATE trips SET last_organized_at = ?, updated_at = ? WHERE id = ?",
        (now, now, trip_id),
    )

    return {
        "trip_id": trip_id,
        "trip_name": trip["name"],
        "kept_exported": kept_exported,
        "archived_moved": archived_moved,
        "saved_bytes": saved_bytes,
        "skipped_missing": skipped_missing,
        "curated_dir": str(trip_curated_root),
        "archive_dir": str(trip_archive_root),
        "organized_at": now,
    }


def restore_archived_photos(
    conn: sqlite3.Connection,
    trip_id: int,
    photo_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Restore archived duplicate photos back to the active inbox."""
    if photo_ids:
        placeholders = ",".join("?" for _ in photo_ids)
        rows = conn.execute(
            f"SELECT * FROM photos WHERE trip_id = ? AND status = 'archived' AND id IN ({placeholders})",
            [trip_id, *photo_ids],
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM photos WHERE trip_id = ? AND status = 'archived'",
            (trip_id,),
        ).fetchall()

    trip_inbox = config.INBOX_DIR / f"trip_{trip_id}"
    trip_inbox.mkdir(parents=True, exist_ok=True)

    restored = 0
    for row in rows:
        archived = Path(row["archived_path"] or row["stored_path"])
        if not archived.exists():
            continue
        dest = _unique_dest_path(trip_inbox, f"{row['sha256'][:12]}_{row['original_filename']}", row["sha256"])
        shutil.move(str(archived), str(dest))
        conn.execute(
            """
            UPDATE photos
            SET status = 'keep', stored_path = ?, archived_path = NULL
            WHERE id = ?
            """,
            (str(dest), row["id"]),
        )
        restored += 1

    if restored > 0:
        rebuild_trip_groups(conn, trip_id, preserve_reviewed=True)

    return {"trip_id": trip_id, "restored": restored}


def purge_archived_photos(conn: sqlite3.Connection, trip_id: int) -> dict[str, Any]:
    """Permanently delete files in the reversible archive folder for a trip after explicit confirmation."""
    rows = conn.execute(
        "SELECT id, archived_path, thumb_path, preview_path, file_size FROM photos WHERE trip_id = ? AND status = 'archived'",
        (trip_id,),
    ).fetchall()

    deleted = 0
    freed_bytes = 0
    for row in rows:
        for p_str in (row["archived_path"], row["thumb_path"], row["preview_path"]):
            if p_str:
                p = Path(p_str)
                if p.exists() and p.is_file():
                    try:
                        p.unlink()
                    except OSError:
                        pass
        freed_bytes += int(row["file_size"] or 0)
        conn.execute("DELETE FROM photos WHERE id = ?", (row["id"],))
        deleted += 1

    return {"trip_id": trip_id, "deleted": deleted, "freed_bytes": freed_bytes}
