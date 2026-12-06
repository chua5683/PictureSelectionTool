"""User preference weights, presets, grouping sensitivity, and learning history endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.database import DEFAULT_LEARNED_WEIGHTS, db_session, utc_now_iso
from backend.preferences import (
    FEATURE_KEYS,
    FEATURE_LABELS,
    PRESETS,
    load_preference_profile,
    normalize_weights,
    rescore_trip_photos,
)

router = APIRouter(prefix="/api/preferences", tags=["preferences"])


class UpdatePreferencesRequest(BaseModel):
    preset_name: str | None = None
    explicit_weights: dict[str, float] | None = None
    similarity_threshold: float | None = Field(default=None, ge=0.5, le=0.98)
    time_window_seconds: int | None = Field(default=None, ge=5, le=3600)
    trip_id_to_rescore: int | None = None


@router.get("")
def get_preferences() -> dict[str, Any]:
    with db_session() as conn:
        profile = load_preference_profile(conn)
        recent_events = conn.execute(
            "SELECT * FROM feedback_events ORDER BY id DESC LIMIT 12"
        ).fetchall()
        events = []
        for e in recent_events:
            d = dict(e)
            d["feature_diff"] = json.loads(d.pop("feature_diff_json") or "{}")
            events.append(d)

        return {
            "profile": profile,
            "presets": PRESETS,
            "feature_labels": FEATURE_LABELS,
            "recent_feedback": events,
        }


@router.put("")
def update_preferences(req: UpdatePreferencesRequest) -> dict[str, Any]:
    with db_session() as conn:
        profile = load_preference_profile(conn)
        preset_name = profile["preset_name"]
        explicit = dict(profile["explicit_weights"])

        if req.preset_name is not None:
            if req.preset_name in PRESETS:
                preset_name = req.preset_name
                explicit = dict(PRESETS[req.preset_name]["weights"])
            elif req.preset_name == "custom":
                preset_name = "custom"
            else:
                raise HTTPException(status_code=400, detail=f"Unknown preset: {req.preset_name}")

        if req.explicit_weights is not None:
            for k in FEATURE_KEYS:
                if k in req.explicit_weights:
                    explicit[k] = float(req.explicit_weights[k])
            explicit = normalize_weights(explicit)
            if req.preset_name is None:
                preset_name = "custom"

        sim_thresh = req.similarity_threshold if req.similarity_threshold is not None else profile["similarity_threshold"]
        time_win = req.time_window_seconds if req.time_window_seconds is not None else profile["time_window_seconds"]

        conn.execute(
            """
            UPDATE preference_profile
            SET preset_name = ?,
                explicit_weights_json = ?,
                similarity_threshold = ?,
                time_window_seconds = ?,
                updated_at = ?
            WHERE id = 1
            """,
            (preset_name, json.dumps(explicit), sim_thresh, time_win, utc_now_iso()),
        )

        # Rescore all trips (or specified trip) so recommendations reflect the updated preferences immediately
        if req.trip_id_to_rescore is not None:
            rescore_trip_photos(conn, req.trip_id_to_rescore)
        else:
            trips = conn.execute("SELECT id FROM trips").fetchall()
            for t in trips:
                rescore_trip_photos(conn, int(t["id"]))

        return {
            "profile": load_preference_profile(conn),
            "presets": PRESETS,
        }


@router.post("/reset-learned")
def reset_learned_preferences() -> dict[str, Any]:
    """Reset the adaptive learned deltas back to zero while keeping explicit sliders."""
    with db_session() as conn:
        conn.execute(
            """
            UPDATE preference_profile
            SET learned_weights_json = ?, feedback_count = 0, updated_at = ?
            WHERE id = 1
            """,
            (json.dumps(DEFAULT_LEARNED_WEIGHTS), utc_now_iso()),
        )
        conn.execute("DELETE FROM feedback_events")
        trips = conn.execute("SELECT id FROM trips").fetchall()
        for t in trips:
            rescore_trip_photos(conn, int(t["id"]))

        return {"profile": load_preference_profile(conn), "reset": True}
