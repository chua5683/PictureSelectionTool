"""Tests for visual quality analysis and same-frame burst grouping."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.analyzer import analyze_image
from backend.grouper import group_similar_photos
from backend.routers.sync import _render_scene_forest, _render_scene_street, _render_scene_sunset


def test_sharp_photo_beats_blurry_and_dark_photo(tmp_path: Path):
    sharp_path = tmp_path / "sunset_sharp.jpg"
    blurry_path = tmp_path / "sunset_blurry.jpg"
    dark_path = tmp_path / "sunset_dark.jpg"

    sharp_path.write_bytes(_render_scene_sunset(brightness_shift=1.0, blur_radius=0.0, seed=1))
    blurry_path.write_bytes(_render_scene_sunset(brightness_shift=1.0, blur_radius=3.5, seed=2))
    dark_path.write_bytes(_render_scene_sunset(brightness_shift=0.35, blur_radius=0.5, seed=3))

    a_sharp = analyze_image(sharp_path)
    a_blurry = analyze_image(blurry_path)
    a_dark = analyze_image(dark_path)

    assert a_sharp.metrics["sharpness"] > a_blurry.metrics["sharpness"] + 0.10
    assert a_sharp.metrics["exposure"] > a_dark.metrics["exposure"] + 0.10


def test_grouper_clusters_same_frame_and_separates_different_scenes(tmp_path: Path):
    files = [
        ("s1.jpg", _render_scene_sunset(brightness_shift=1.0, blur_radius=0.0, seed=1), 0),
        ("s2.jpg", _render_scene_sunset(brightness_shift=0.95, blur_radius=2.5, seed=2), 3),
        ("st1.jpg", _render_scene_street(contrast_boost=1.05, blur_radius=0.0), 120),
        ("st2.jpg", _render_scene_street(contrast_boost=0.85, blur_radius=2.0, crop_shift=4), 124),
        ("f1.jpg", _render_scene_forest(), 300),
    ]

    base = datetime(2026, 7, 1, 14, 0, 0, tzinfo=timezone.utc)
    rows = []
    for idx, (name, data, offset) in enumerate(files, start=1):
        p = tmp_path / name
        p.write_bytes(data)
        analysis = analyze_image(p)
        rows.append(
            {
                "id": idx,
                "phash": analysis.phash,
                "dhash": analysis.dhash,
                "color_hist_json": json.dumps(analysis.color_hist),
                "taken_at": (base + timedelta(seconds=offset)).isoformat(),
            }
        )

    groups = group_similar_photos(rows, similarity_threshold=0.75, time_window_seconds=45)
    burst_sets = [sorted(g["photo_ids"]) for g in groups if g["group_type"] == "burst"]
    single_sets = [g["photo_ids"] for g in groups if g["group_type"] == "single"]

    assert [1, 2] in burst_sets
    assert [3, 4] in burst_sets
    assert [5] in single_sets
