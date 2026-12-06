"""Tests for user preference scoring and online pairwise preference learning."""

from __future__ import annotations

from pathlib import Path

from backend import config
from backend.database import db_session, init_db
from backend.preferences import (
    load_preference_profile,
    record_pairwise_preference,
    score_photo,
)


def test_online_learning_adapts_weights_from_user_picks(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(config, "INBOX_DIR", tmp_path / "inbox")
    monkeypatch.setattr(config, "CURATED_DIR", tmp_path / "curated")
    monkeypatch.setattr(config, "ARCHIVE_DIR", tmp_path / "archive")
    monkeypatch.setattr(config, "THUMBS_DIR", tmp_path / "thumbs")
    init_db()

    # Photo A is colorful & well-composed, Photo B is sharper but dull
    colorful_photo = {
        "sharpness": 0.55,
        "exposure": 0.65,
        "faces": 0.50,
        "composition": 0.85,
        "color": 0.92,
    }
    sharp_dull_photo = {
        "sharpness": 0.92,
        "exposure": 0.65,
        "faces": 0.50,
        "composition": 0.50,
        "color": 0.30,
    }

    with db_session() as conn:
        before = load_preference_profile(conn)
        before_color_w = before["effective_weights"]["color"]
        before_sharp_w = before["effective_weights"]["sharpness"]

        # Simulate user repeatedly picking the colorful, well-composed shot over the sharp dull one
        for gid in range(1, 5):
            record_pairwise_preference(
                conn=conn,
                trip_id=1,
                group_id=gid,
                chosen_photo_id=100 + gid,
                chosen_metrics=colorful_photo,
                rejected_items=[(200 + gid, sharp_dull_photo)],
            )

        after = load_preference_profile(conn)
        assert after["feedback_count"] == 4
        assert after["effective_weights"]["color"] > before_color_w
        assert after["effective_weights"]["sharpness"] < before_sharp_w
        assert score_photo(colorful_photo, after["effective_weights"]) > score_photo(
            sharp_dull_photo, after["effective_weights"]
        )
