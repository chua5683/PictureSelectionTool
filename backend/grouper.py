"""Cluster near-duplicate / same-frame / burst photos into selectable groups."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import imagehash
import numpy as np


@dataclass
class PhotoItem:
    id: int
    phash: str
    dhash: str
    color_hist: np.ndarray
    taken_at: datetime | None
    taken_at_raw: str | None


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _hash_similarity(h1: str, h2: str) -> float:
    if not h1 or not h2:
        return 0.0
    try:
        a = imagehash.hex_to_hash(h1)
        b = imagehash.hex_to_hash(h2)
        bits = a.hash.size
        dist = a - b
        return max(0.0, 1.0 - (dist / float(bits)))
    except Exception:
        return 0.0


def _hist_similarity(v1: np.ndarray, v2: np.ndarray) -> float:
    if v1.size == 0 or v2.size == 0 or v1.size != v2.size:
        return 0.0
    dot = float(np.dot(v1, v2))
    return max(0.0, min(1.0, dot))


def visual_similarity(a: PhotoItem, b: PhotoItem) -> float:
    """Combined visual similarity in [0, 1] using pHash, dHash, and HSV color histogram."""
    p_sim = _hash_similarity(a.phash, b.phash)
    d_sim = _hash_similarity(a.dhash, b.dhash)
    c_sim = _hist_similarity(a.color_hist, b.color_hist)
    return 0.45 * p_sim + 0.35 * d_sim + 0.20 * c_sim


def _time_diff_seconds(a: PhotoItem, b: PhotoItem) -> float | None:
    if a.taken_at is None or b.taken_at is None:
        return None
    try:
        ta = a.taken_at.replace(tzinfo=None)
        tb = b.taken_at.replace(tzinfo=None)
        return abs((ta - tb).total_seconds())
    except Exception:
        return None


def group_similar_photos(
    photo_rows: list[dict[str, Any]],
    similarity_threshold: float = 0.78,
    time_window_seconds: int = 45,
) -> list[dict[str, Any]]:
    """Group photos taken at the same frame/position or burst sequence.

    Uses chronological ordering + greedy medoid/centroid linkage to prevent
    transitive drift across unrelated photos while catching bursts and
    re-framed duplicates at the same location.
    """
    items: list[PhotoItem] = []
    for row in photo_rows:
        hist_list = json.loads(row.get("color_hist_json") or "[]")
        items.append(
            PhotoItem(
                id=int(row["id"]),
                phash=row.get("phash") or "",
                dhash=row.get("dhash") or "",
                color_hist=np.array(hist_list, dtype=np.float32),
                taken_at=_parse_iso(row.get("taken_at")),
                taken_at_raw=row.get("taken_at"),
            )
        )

    # Sort chronologically (fallback to photo id)
    items.sort(key=lambda x: (x.taken_at.replace(tzinfo=None) if x.taken_at else datetime.min, x.id))

    clusters: list[list[PhotoItem]] = []
    cluster_sims: list[list[float]] = []

    # High-confidence visual threshold allows grouping exact same frame even if taken minutes apart
    strict_visual_threshold = min(0.95, max(similarity_threshold + 0.08, 0.86))

    for item in items:
        best_cluster_idx: int | None = None
        best_sim = -1.0

        for idx, cluster in enumerate(clusters):
            # Compare against anchor (first) and latest member of cluster to avoid chain drift
            refs = [cluster[0]] if len(cluster) == 1 else [cluster[0], cluster[-1]]
            sims = [visual_similarity(item, ref) for ref in refs]
            avg_sim = float(np.mean(sims))
            max_sim = max(sims)

            dt = _time_diff_seconds(item, cluster[-1])
            within_time = dt is not None and dt <= time_window_seconds

            # Match if:
            # 1) Within burst time window and visually similar above threshold
            # 2) Same frame / landmark even outside short burst window (very high visual similarity)
            # 3) Missing timestamps on one/both photos, use slightly tighter visual threshold
            is_match = False
            if within_time and avg_sim >= similarity_threshold:
                is_match = True
            elif dt is None and avg_sim >= min(0.92, similarity_threshold + 0.03):
                is_match = True
            elif max_sim >= strict_visual_threshold and avg_sim >= similarity_threshold:
                is_match = True

            if is_match and avg_sim > best_sim:
                best_sim = avg_sim
                best_cluster_idx = idx

        if best_cluster_idx is not None:
            clusters[best_cluster_idx].append(item)
            cluster_sims[best_cluster_idx].append(best_sim)
        else:
            clusters.append([item])
            cluster_sims.append([1.0])

    result: list[dict[str, Any]] = []
    burst_counter = 0
    for cluster, sims in zip(clusters, cluster_sims):
        is_burst = len(cluster) > 1
        taken_start = cluster[0].taken_at_raw
        taken_end = cluster[-1].taken_at_raw

        time_hint = ""
        if cluster[0].taken_at:
            time_hint = cluster[0].taken_at.strftime("%b %d, %H:%M")

        if is_burst:
            burst_counter += 1
            label = f"Similar Set #{burst_counter} · {len(cluster)} shots"
            if time_hint:
                label += f" ({time_hint})"
        else:
            label = f"Single Shot ({time_hint})" if time_hint else "Single Shot"

        avg_sim = round(float(np.mean(sims)), 3) if sims else 1.0
        result.append(
            {
                "photo_ids": [p.id for p in cluster],
                "group_type": "burst" if is_burst else "single",
                "label": label,
                "avg_similarity": avg_sim,
                "taken_start": taken_start,
                "taken_end": taken_end,
            }
        )

    # Sort so multi-photo burst groups appear first for fast culling!
    result.sort(key=lambda g: (0 if g["group_type"] == "burst" else 1, -len(g["photo_ids"]), g["taken_start"] or ""))
    return result
