"""Duplicate/burst group browsing, best-photo selection, and online preference learning endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.database import db_session, utc_now_iso
from backend.preferences import (
    explain_winner,
    load_preference_profile,
    record_pairwise_preference,
    rescore_trip_photos,
)

router = APIRouter(prefix="/api/groups", tags=["groups"])


class SelectBestRequest(BaseModel):
    photo_id: int
    learn: bool = True


class TogglePhotoStatusRequest(BaseModel):
    status: str  # keep | reject


def _serialize_group(conn, grp_row, effective_weights: dict[str, float]) -> dict[str, Any]:
    gid = int(grp_row["id"])
    photo_rows = conn.execute(
        """
        SELECT * FROM photos
        WHERE group_id = ? AND status != 'archived'
        ORDER BY quality_score DESC, taken_at ASC, id ASC
        """,
        (gid,),
    ).fetchall()

    metrics_by_id: dict[int, dict[str, Any]] = {}
    photos = []
    for p in photo_rows:
        m = json.loads(p["metrics_json"] or "{}")
        metrics_by_id[int(p["id"])] = m
        photos.append(
            {
                "id": int(p["id"]),
                "trip_id": int(p["trip_id"]),
                "original_filename": p["original_filename"],
                "source_type": p["source_type"],
                "file_size": int(p["file_size"]),
                "width": int(p["width"]),
                "height": int(p["height"]),
                "taken_at": p["taken_at"],
                "camera_model": p["camera_model"],
                "gps_lat": p["gps_lat"],
                "gps_lon": p["gps_lon"],
                "quality_score": float(p["quality_score"] or 0.0),
                "status": p["status"],
                "is_recommended": bool(p["is_recommended"]),
                "metrics": m,
                "thumb_url": f"/api/trips/photos/{p['id']}/media?size=thumb",
                "preview_url": f"/api/trips/photos/{p['id']}/media?size=preview",
                "original_url": f"/api/trips/photos/{p['id']}/media?size=original",
            }
        )

    rec_id = grp_row["recommended_photo_id"]
    reasons: list[str] = []
    if rec_id and int(rec_id) in metrics_by_id:
        peer_metrics = [m for pid, m in metrics_by_id.items() if pid != int(rec_id)]
        reasons = explain_winner(metrics_by_id[int(rec_id)], peer_metrics, effective_weights)

    return {
        "id": gid,
        "trip_id": int(grp_row["trip_id"]),
        "label": grp_row["label"],
        "group_type": grp_row["group_type"],
        "recommended_photo_id": int(rec_id) if rec_id else None,
        "selected_photo_id": int(grp_row["selected_photo_id"]) if grp_row["selected_photo_id"] else None,
        "reviewed": bool(grp_row["reviewed"]),
        "avg_similarity": float(grp_row["avg_similarity"] or 1.0),
        "taken_start": grp_row["taken_start"],
        "taken_end": grp_row["taken_end"],
        "recommendation_reasons": reasons,
        "photos": photos,
    }


@router.get("/trip/{trip_id}")
def list_trip_groups(
    trip_id: int,
    filter_by: str = Query(default="all", pattern="^(all|bursts|unreviewed|reviewed|singles)$"),
) -> dict[str, Any]:
    with db_session() as conn:
        profile = load_preference_profile(conn)
        where = ["trip_id = ?"]
        params: list[Any] = [trip_id]

        if filter_by == "bursts":
            where.append("group_type = 'burst'")
        elif filter_by == "singles":
            where.append("group_type = 'single'")
        elif filter_by == "unreviewed":
            where.append("reviewed = 0")
        elif filter_by == "reviewed":
            where.append("reviewed = 1")

        rows = conn.execute(
            f"""
            SELECT * FROM photo_groups
            WHERE {' AND '.join(where)}
            ORDER BY CASE WHEN group_type = 'burst' THEN 0 ELSE 1 END,
                     reviewed ASC,
                     id ASC
            """,
            params,
        ).fetchall()

        groups = [_serialize_group(conn, r, profile["effective_weights"]) for r in rows]
        # Hide empty groups (e.g., all archived)
        groups = [g for g in groups if g["photos"]]
        return {
            "trip_id": trip_id,
            "count": len(groups),
            "groups": groups,
            "preference_profile": profile,
        }


@router.post("/{group_id}/select-best")
def select_best_in_group(group_id: int, req: SelectBestRequest) -> dict[str, Any]:
    """Select the winning photo in a duplicate group, mark others rejected, and learn user preference."""
    with db_session() as conn:
        grp = conn.execute("SELECT * FROM photo_groups WHERE id = ?", (group_id,)).fetchone()
        if not grp:
            raise HTTPException(status_code=404, detail="Group not found")

        trip_id = int(grp["trip_id"])
        photos = conn.execute(
            "SELECT id, metrics_json FROM photos WHERE group_id = ? AND status != 'archived'",
            (group_id,),
        ).fetchall()

        photo_map = {int(p["id"]): json.loads(p["metrics_json"] or "{}") for p in photos}
        if req.photo_id not in photo_map:
            raise HTTPException(status_code=400, detail="Photo does not belong to this group")

        for pid in photo_map:
            st = "keep" if pid == req.photo_id else "reject"
            conn.execute("UPDATE photos SET status = ? WHERE id = ?", (st, pid))

        conn.execute(
            "UPDATE photo_groups SET selected_photo_id = ?, reviewed = 1 WHERE id = ?",
            (req.photo_id, group_id),
        )
        conn.execute("UPDATE trips SET updated_at = ? WHERE id = ?", (utc_now_iso(), trip_id))

        updated_profile = load_preference_profile(conn)
        learned_applied = False

        # Learn from pairwise choice when group has multiple photos
        if req.learn and len(photo_map) > 1:
            chosen_metrics = photo_map[req.photo_id]
            rejected_items = [(pid, m) for pid, m in photo_map.items() if pid != req.photo_id]
            updated_profile = record_pairwise_preference(
                conn=conn,
                trip_id=trip_id,
                group_id=group_id,
                chosen_photo_id=req.photo_id,
                chosen_metrics=chosen_metrics,
                rejected_items=rejected_items,
            )
            rescore_trip_photos(conn, trip_id)
            learned_applied = True

        refreshed_grp = conn.execute("SELECT * FROM photo_groups WHERE id = ?", (group_id,)).fetchone()
        return {
            "group": _serialize_group(conn, refreshed_grp, updated_profile["effective_weights"]),
            "learned_applied": learned_applied,
            "preference_profile": updated_profile,
        }


@router.post("/{group_id}/photos/{photo_id}/status")
def toggle_photo_status(group_id: int, photo_id: int, req: TogglePhotoStatusRequest) -> dict[str, Any]:
    """Allow keeping multiple photos in a group or rejecting a single shot explicitly."""
    if req.status not in ("keep", "reject"):
        raise HTTPException(status_code=400, detail="status must be 'keep' or 'reject'")

    with db_session() as conn:
        grp = conn.execute("SELECT * FROM photo_groups WHERE id = ?", (group_id,)).fetchone()
        if not grp:
            raise HTTPException(status_code=404, detail="Group not found")

        photo = conn.execute(
            "SELECT id FROM photos WHERE id = ? AND group_id = ?",
            (photo_id, group_id),
        ).fetchone()
        if not photo:
            raise HTTPException(status_code=404, detail="Photo not found in group")

        conn.execute("UPDATE photos SET status = ? WHERE id = ?", (req.status, photo_id))
        conn.execute("UPDATE photo_groups SET reviewed = 1 WHERE id = ?", (group_id,))
        if req.status == "keep":
            conn.execute("UPDATE photo_groups SET selected_photo_id = ? WHERE id = ?", (photo_id, group_id))

        profile = load_preference_profile(conn)
        refreshed_grp = conn.execute("SELECT * FROM photo_groups WHERE id = ?", (group_id,)).fetchone()
        return {"group": _serialize_group(conn, refreshed_grp, profile["effective_weights"])}


@router.post("/trip/{trip_id}/accept-recommended")
def accept_all_recommended(trip_id: int) -> dict[str, Any]:
    """Mark all unreviewed groups in a trip as reviewed using the top preference-scored recommendation."""
    with db_session() as conn:
        groups = conn.execute(
            "SELECT id, recommended_photo_id FROM photo_groups WHERE trip_id = ? AND reviewed = 0",
            (trip_id,),
        ).fetchall()

        accepted = 0
        for g in groups:
            rec_id = g["recommended_photo_id"]
            if not rec_id:
                continue
            gid = int(g["id"])
            conn.execute(
                "UPDATE photos SET status = CASE WHEN id = ? THEN 'keep' ELSE 'reject' END WHERE group_id = ? AND status != 'archived'",
                (rec_id, gid),
            )
            conn.execute(
                "UPDATE photo_groups SET selected_photo_id = ?, reviewed = 1 WHERE id = ?",
                (rec_id, gid),
            )
            accepted += 1

        return {"trip_id": trip_id, "accepted_groups": accepted}
