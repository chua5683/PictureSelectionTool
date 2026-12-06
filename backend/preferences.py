"""User preference profile, scoring engine, presets, and online pairwise preference learning."""

from __future__ import annotations

import json
import math
import sqlite3
from typing import Any

from backend.database import DEFAULT_EXPLICIT_WEIGHTS, DEFAULT_LEARNED_WEIGHTS, utc_now_iso

FEATURE_KEYS = ("sharpness", "exposure", "faces", "composition", "color")

FEATURE_LABELS = {
    "sharpness": "Sharpness & focus",
    "exposure": "Exposure & dynamic range",
    "faces": "Faces, open eyes & smiles",
    "composition": "Composition & framing",
    "color": "Color & vibrancy",
}

PRESETS: dict[str, dict[str, Any]] = {
    "balanced": {
        "name": "Balanced Travel",
        "description": "All-around mix of crisp focus, clean exposure, natural expressions, and framing.",
        "weights": {
            "sharpness": 0.30,
            "exposure": 0.20,
            "faces": 0.20,
            "composition": 0.15,
            "color": 0.15,
        },
    },
    "portraits": {
        "name": "People & Portraits",
        "description": "Prioritizes open eyes, smiles, and sharp faces above everything else.",
        "weights": {
            "sharpness": 0.25,
            "exposure": 0.15,
            "faces": 0.40,
            "composition": 0.12,
            "color": 0.08,
        },
    },
    "landscape": {
        "name": "Landscapes & Architecture",
        "description": "Favors razor-sharp detail, balanced lighting, composition, and rich colors.",
        "weights": {
            "sharpness": 0.32,
            "exposure": 0.24,
            "faces": 0.04,
            "composition": 0.22,
            "color": 0.18,
        },
    },
    "sharp_action": {
        "name": "Crisp Action",
        "description": "Aggressively prefers the least blurry, sharpest shot in a fast burst.",
        "weights": {
            "sharpness": 0.50,
            "exposure": 0.18,
            "faces": 0.12,
            "composition": 0.12,
            "color": 0.08,
        },
    },
    "vibrant": {
        "name": "Vibrant & Social",
        "description": "Highlights lively colors, punchy exposure, and flattering framing.",
        "weights": {
            "sharpness": 0.22,
            "exposure": 0.20,
            "faces": 0.18,
            "composition": 0.15,
            "color": 0.25,
        },
    },
}


def normalize_weights(raw: dict[str, float]) -> dict[str, float]:
    cleaned = {k: max(0.01, float(raw.get(k, 0.2))) for k in FEATURE_KEYS}
    total = sum(cleaned.values()) or 1.0
    return {k: round(v / total, 4) for k, v in cleaned.items()}


def get_effective_weights(
    explicit_weights: dict[str, float],
    learned_weights: dict[str, float],
) -> dict[str, float]:
    """Blend explicit user weights with learned delta adjustments from past selections."""
    combined = {}
    for k in FEATURE_KEYS:
        base = float(explicit_weights.get(k, DEFAULT_EXPLICIT_WEIGHTS[k]))
        delta = float(learned_weights.get(k, 0.0))
        combined[k] = max(0.02, base + delta)
    total = sum(combined.values()) or 1.0
    return {k: round(v / total, 4) for k, v in combined.items()}


def load_preference_profile(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM preference_profile WHERE id = 1").fetchone()
    if not row:
        explicit = dict(DEFAULT_EXPLICIT_WEIGHTS)
        learned = dict(DEFAULT_LEARNED_WEIGHTS)
        return {
            "preset_name": "balanced",
            "explicit_weights": explicit,
            "learned_weights": learned,
            "effective_weights": get_effective_weights(explicit, learned),
            "learning_rate": 0.18,
            "feedback_count": 0,
            "similarity_threshold": 0.78,
            "time_window_seconds": 45,
            "updated_at": utc_now_iso(),
        }
    explicit = json.loads(row["explicit_weights_json"])
    learned = json.loads(row["learned_weights_json"])
    return {
        "preset_name": row["preset_name"],
        "explicit_weights": explicit,
        "learned_weights": learned,
        "effective_weights": get_effective_weights(explicit, learned),
        "learning_rate": float(row["learning_rate"]),
        "feedback_count": int(row["feedback_count"]),
        "similarity_threshold": float(row["similarity_threshold"]),
        "time_window_seconds": int(row["time_window_seconds"]),
        "updated_at": row["updated_at"],
    }


def score_photo(metrics: dict[str, Any], effective_weights: dict[str, float]) -> float:
    """Compute a 0..100 preference-weighted quality score for a photo."""
    if not metrics:
        return 0.0
    total = 0.0
    for k in FEATURE_KEYS:
        total += float(metrics.get(k, 0.5)) * float(effective_weights.get(k, 0.2))
    return round(total * 100.0, 2)


def explain_winner(
    winner_metrics: dict[str, Any],
    peer_metrics_list: list[dict[str, Any]],
    effective_weights: dict[str, float],
) -> list[str]:
    """Generate concise human-readable reasons explaining why the winner stands out."""
    if not winner_metrics:
        return []
    reasons: list[str] = []

    if winner_metrics.get("face_count", 0) > 0:
        if winner_metrics.get("smiling_faces", 0) > 0 and winner_metrics.get("eyes_open_faces", 0) > 0:
            reasons.append("Open eyes & smile detected")
        elif winner_metrics.get("eyes_open_faces", 0) > 0:
            reasons.append("Eyes clearly open")

    if peer_metrics_list:
        advantages: list[tuple[float, str, float]] = []
        for k in FEATURE_KEYS:
            peer_avg = sum(float(m.get(k, 0.5)) for m in peer_metrics_list) / len(peer_metrics_list)
            diff = float(winner_metrics.get(k, 0.5)) - peer_avg
            weighted_gain = diff * float(effective_weights.get(k, 0.2))
            if diff > 0.03:
                advantages.append((weighted_gain, k, diff))
        advantages.sort(reverse=True)
        for _, key, diff in advantages[:2]:
            pct = int(round(diff * 100))
            reasons.append(f"Better {FEATURE_LABELS[key].lower()} (+{pct}%)")

    if not reasons:
        top_key = max(FEATURE_KEYS, key=lambda k: float(winner_metrics.get(k, 0.0)) * float(effective_weights.get(k, 0.2)))
        reasons.append(f"Strongest {FEATURE_LABELS[top_key].lower()}")

    return reasons[:3]


def record_pairwise_preference(
    conn: sqlite3.Connection,
    trip_id: int,
    group_id: int,
    chosen_photo_id: int,
    chosen_metrics: dict[str, Any],
    rejected_items: list[tuple[int, dict[str, Any]]],
) -> dict[str, Any]:
    """Update learned preference weights using online Bradley-Terry / logistic gradient ascent.

    When the user selects photo A over rejected peers B_i, we nudge learned_weights
    toward the features where A beats B_i, proportional to how surprising the choice was.
    """
    profile = load_preference_profile(conn)
    explicit = profile["explicit_weights"]
    learned = dict(profile["learned_weights"])
    lr = float(profile["learning_rate"])
    feedback_count = int(profile["feedback_count"])

    effective = get_effective_weights(explicit, learned)
    now = utc_now_iso()

    for rej_id, rej_metrics in rejected_items:
        if not chosen_metrics or not rej_metrics:
            continue
        diff = {
            k: round(float(chosen_metrics.get(k, 0.5)) - float(rej_metrics.get(k, 0.5)), 4)
            for k in FEATURE_KEYS
        }
        # Margin under current effective weights
        margin = sum(effective[k] * diff[k] for k in FEATURE_KEYS)
        # Logistic loss gradient: higher update when user disagrees with current model
        prob_chosen = 1.0 / (1.0 + math.exp(-6.0 * margin))
        error = 1.0 - prob_chosen

        # Gentle decay with feedback count so weights stabilize over time
        step = lr * error / (1.0 + 0.04 * feedback_count)

        for k in FEATURE_KEYS:
            # L2 pull toward 0 prevents unbounded drift
            learned[k] = round(max(-0.35, min(0.45, learned.get(k, 0.0) * 0.99 + step * diff[k])), 4)

        conn.execute(
            """
            INSERT INTO feedback_events (
                trip_id, group_id, chosen_photo_id, rejected_photo_id, feature_diff_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (trip_id, group_id, chosen_photo_id, rej_id, json.dumps(diff), now),
        )
        feedback_count += 1

    conn.execute(
        """
        UPDATE preference_profile
        SET learned_weights_json = ?, feedback_count = ?, updated_at = ?
        WHERE id = 1
        """,
        (json.dumps(learned), feedback_count, now),
    )

    return load_preference_profile(conn)


def rescore_trip_photos(conn: sqlite3.Connection, trip_id: int) -> None:
    """Recompute quality_score for all photos in a trip and refresh recommendations for unreviewed groups."""
    profile = load_preference_profile(conn)
    weights = profile["effective_weights"]

    photos = conn.execute(
        "SELECT id, group_id, metrics_json FROM photos WHERE trip_id = ?",
        (trip_id,),
    ).fetchall()

    scores_by_group: dict[int, list[tuple[float, int]]] = {}
    for row in photos:
        metrics = json.loads(row["metrics_json"] or "{}")
        score = score_photo(metrics, weights)
        conn.execute("UPDATE photos SET quality_score = ?, is_recommended = 0 WHERE id = ?", (score, row["id"]))
        if row["group_id"] is not None:
            scores_by_group.setdefault(int(row["group_id"]), []).append((score, int(row["id"])))

    groups = conn.execute(
        "SELECT id, reviewed FROM photo_groups WHERE trip_id = ?",
        (trip_id,),
    ).fetchall()

    for grp in groups:
        gid = int(grp["id"])
        candidates = scores_by_group.get(gid, [])
        if not candidates:
            continue
        candidates.sort(key=lambda x: (-x[0], x[1]))
        best_photo_id = candidates[0][1]

        conn.execute("UPDATE photos SET is_recommended = 1 WHERE id = ?", (best_photo_id,))
        conn.execute(
            "UPDATE photo_groups SET recommended_photo_id = ? WHERE id = ?",
            (best_photo_id, gid),
        )

        # For unreviewed groups, auto-propose the recommended best shot as selected
        if not grp["reviewed"]:
            conn.execute(
                "UPDATE photo_groups SET selected_photo_id = ? WHERE id = ?",
                (best_photo_id, gid),
            )
            for _, pid in candidates:
                status = "keep" if pid == best_photo_id else "reject"
                conn.execute("UPDATE photos SET status = ? WHERE id = ?", (status, pid))
