"""Trip/event album management, photo media serving, and non-destructive organization endpoints."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend import config
from backend.database import db_session, utc_now_iso
from backend.organizer import (
    finalize_trip_selections,
    purge_archived_photos,
    restore_archived_photos,
)
from backend.sync_service import rebuild_trip_groups

router = APIRouter(prefix="/api/trips", tags=["trips"])


class CreateTripRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class RegroupRequest(BaseModel):
    similarity_threshold: float | None = Field(default=None, ge=0.5, le=0.98)
    time_window_seconds: int | None = Field(default=None, ge=5, le=3600)
    preserve_reviewed: bool = True


class FinalizeRequest(BaseModel):
    custom_curated_dir: str | None = None


class RestoreRequest(BaseModel):
    photo_ids: list[int] | None = None


def _trip_stats(conn, trip_id: int) -> dict[str, Any]:
    counts = conn.execute(
        """
        SELECT
            COUNT(*) as total_photos,
            SUM(CASE WHEN status = 'keep' THEN 1 ELSE 0 END) as keep_count,
            SUM(CASE WHEN status = 'reject' THEN 1 ELSE 0 END) as reject_count,
            SUM(CASE WHEN status = 'archived' THEN 1 ELSE 0 END) as archived_count,
            SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) as pending_count,
            SUM(CASE WHEN status = 'reject' THEN file_size ELSE 0 END) as reclaimable_bytes,
            SUM(CASE WHEN status = 'archived' THEN file_size ELSE 0 END) as archived_bytes
        FROM photos WHERE trip_id = ?
        """,
        (trip_id,),
    ).fetchone()

    grp_counts = conn.execute(
        """
        SELECT
            COUNT(*) as total_groups,
            SUM(CASE WHEN group_type = 'burst' THEN 1 ELSE 0 END) as burst_groups,
            SUM(CASE WHEN reviewed = 1 THEN 1 ELSE 0 END) as reviewed_groups,
            SUM(CASE WHEN group_type = 'burst' AND reviewed = 1 THEN 1 ELSE 0 END) as reviewed_bursts
        FROM photo_groups WHERE trip_id = ?
        """,
        (trip_id,),
    ).fetchone()

    return {
        "total_photos": int(counts["total_photos"] or 0),
        "keep_count": int(counts["keep_count"] or 0),
        "reject_count": int(counts["reject_count"] or 0),
        "archived_count": int(counts["archived_count"] or 0),
        "pending_count": int(counts["pending_count"] or 0),
        "reclaimable_bytes": int(counts["reclaimable_bytes"] or 0),
        "archived_bytes": int(counts["archived_bytes"] or 0),
        "total_groups": int(grp_counts["total_groups"] or 0),
        "burst_groups": int(grp_counts["burst_groups"] or 0),
        "reviewed_groups": int(grp_counts["reviewed_groups"] or 0),
        "reviewed_bursts": int(grp_counts["reviewed_bursts"] or 0),
    }


@router.get("")
def list_trips() -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM trips ORDER BY updated_at DESC, id DESC").fetchall()
        result = []
        for r in rows:
            item = dict(r)
            item["stats"] = _trip_stats(conn, int(r["id"]))
            result.append(item)
        return result


@router.post("")
def create_trip(req: CreateTripRequest) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            "INSERT INTO trips (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (req.name.strip(), req.description.strip(), now, now),
        )
        tid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM trips WHERE id = ?", (tid,)).fetchone()
        data = dict(row)
        data["stats"] = _trip_stats(conn, tid)
        return data


@router.get("/{trip_id}")
def get_trip(trip_id: int) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Trip not found")
        data = dict(row)
        data["stats"] = _trip_stats(conn, trip_id)
        data["paths"] = {
            "curated_dir": str(config.CURATED_DIR),
            "archive_dir": str(config.ARCHIVE_DIR),
        }
        return data


@router.delete("/{trip_id}")
def delete_trip(trip_id: int) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Trip not found")
        conn.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
        return {"deleted": True, "trip_id": trip_id}


@router.post("/{trip_id}/regroup")
def regroup_trip(trip_id: int, req: RegroupRequest) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Trip not found")
        if req.similarity_threshold is not None or req.time_window_seconds is not None:
            conn.execute(
                """
                UPDATE preference_profile
                SET similarity_threshold = COALESCE(?, similarity_threshold),
                    time_window_seconds = COALESCE(?, time_window_seconds),
                    updated_at = ?
                WHERE id = 1
                """,
                (req.similarity_threshold, req.time_window_seconds, utc_now_iso()),
            )
        summary = rebuild_trip_groups(
            conn,
            trip_id,
            similarity_threshold=req.similarity_threshold,
            time_window_seconds=req.time_window_seconds,
            preserve_reviewed=req.preserve_reviewed,
        )
        return {"trip_id": trip_id, "grouping": summary, "stats": _trip_stats(conn, trip_id)}


@router.post("/{trip_id}/finalize")
def finalize_trip(trip_id: int, req: FinalizeRequest) -> dict[str, Any]:
    with db_session() as conn:
        try:
            summary = finalize_trip_selections(conn, trip_id, custom_curated_dir=req.custom_curated_dir)
            summary["stats"] = _trip_stats(conn, trip_id)
            return summary
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{trip_id}/archived")
def list_archived_photos(trip_id: int) -> list[dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT id, original_filename, file_size, width, height, taken_at,
                   quality_score, archived_path, metrics_json
            FROM photos
            WHERE trip_id = ? AND status = 'archived'
            ORDER BY taken_at DESC, id DESC
            """,
            (trip_id,),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["metrics"] = json.loads(item.pop("metrics_json") or "{}")
            item["thumb_url"] = f"/api/trips/photos/{item['id']}/media?size=thumb"
            item["preview_url"] = f"/api/trips/photos/{item['id']}/media?size=preview"
            out.append(item)
        return out


@router.post("/{trip_id}/restore")
def restore_trip_archive(trip_id: int, req: RestoreRequest) -> dict[str, Any]:
    with db_session() as conn:
        result = restore_archived_photos(conn, trip_id, photo_ids=req.photo_ids)
        result["stats"] = _trip_stats(conn, trip_id)
        return result


@router.delete("/{trip_id}/archived")
def empty_trip_archive(trip_id: int) -> dict[str, Any]:
    with db_session() as conn:
        result = purge_archived_photos(conn, trip_id)
        result["stats"] = _trip_stats(conn, trip_id)
        return result


@router.post("/open-folder")
def open_folder_in_finder(path: str = Query(...)) -> dict[str, Any]:
    """Open a curated or archive folder in macOS Finder."""
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail="Folder does not exist yet")
    # Restrict opening to directories inside user's home or project data dir
    allowed_roots = [config.DATA_DIR.resolve(), Path.home().resolve()]
    if not any(str(target).startswith(str(root)) for root in allowed_roots):
        raise HTTPException(status_code=403, detail="Path not allowed")
    try:
        subprocess.Popen(["open", str(target)])
        return {"opened": True, "path": str(target)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/photos/{photo_id}/media")
def serve_photo_media(
    photo_id: int,
    size: str = Query(default="preview", pattern="^(thumb|preview|original)$"),
) -> FileResponse:
    with db_session() as conn:
        row = conn.execute(
            "SELECT thumb_path, preview_path, stored_path, original_filename FROM photos WHERE id = ?",
            (photo_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Photo not found")

    if size == "thumb":
        path_str = row["thumb_path"] or row["preview_path"] or row["stored_path"]
    elif size == "preview":
        path_str = row["preview_path"] or row["stored_path"]
    else:
        path_str = row["stored_path"]

    path = Path(path_str)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Media file missing on disk")

    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})
