"""End-to-end API workflow tests: sync, dedup, burst culling, learning, finalize & restore."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from backend import config
from backend.database import init_db
from backend.main import app
from backend.routers.sync import _render_scene_forest, _render_scene_sunset


def _setup_isolated_env(tmp_path: Path, monkeypatch) -> TestClient:
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "INBOX_DIR", tmp_path / "inbox")
    monkeypatch.setattr(config, "CURATED_DIR", tmp_path / "curated")
    monkeypatch.setattr(config, "ARCHIVE_DIR", tmp_path / "archive")
    monkeypatch.setattr(config, "THUMBS_DIR", tmp_path / "thumbs")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "library.db")
    monkeypatch.setattr(config, "TOKEN_FILE", tmp_path / ".sync_token")
    init_db()
    return TestClient(app)


def test_full_sync_cull_finalize_restore_workflow(tmp_path: Path, monkeypatch):
    client = _setup_isolated_env(tmp_path, monkeypatch)

    # 1. Create a trip album
    res = client.post("/api/trips", json={"name": "Kyoto Trip", "description": "Autumn vacation"})
    assert res.status_code == 200
    trip_id = res.json()["id"]

    # 2. Check QR sync info endpoint
    info = client.get(f"/api/sync/info?trip_id={trip_id}").json()
    assert info["qr_code_data_uri"].startswith("data:image/png;base64,")
    assert info["sync_token"]

    # 3. Upload a 2-photo burst over Wi-Fi endpoint + verify SHA-256 deduplication on re-upload
    sharp_bytes = _render_scene_sunset(brightness_shift=1.0, blur_radius=0.0, seed=10)
    blurry_bytes = _render_scene_sunset(brightness_shift=0.95, blur_radius=3.2, seed=11)
    unique_bytes = _render_scene_forest()

    upload_res = client.post(
        "/api/sync/upload",
        data={"trip_id": str(trip_id), "device_name": "Test iPhone", "token": info["sync_token"]},
        files=[
            ("files", ("sunset_sharp.jpg", sharp_bytes, "image/jpeg")),
            ("files", ("sunset_blurry.jpg", blurry_bytes, "image/jpeg")),
            ("files", ("forest.jpg", unique_bytes, "image/jpeg")),
        ],
    )
    assert upload_res.status_code == 200
    up_data = upload_res.json()
    assert up_data["imported"] == 3
    assert up_data["skipped_duplicates"] == 0

    # Re-uploading same file should be deduplicated automatically
    dup_res = client.post(
        "/api/sync/upload",
        data={"trip_id": str(trip_id), "device_name": "Test iPhone", "token": info["sync_token"]},
        files=[("files", ("sunset_sharp_copy.jpg", sharp_bytes, "image/jpeg"))],
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["imported"] == 0
    assert dup_res.json()["skipped_duplicates"] == 1

    # 4. List groups: sunset_sharp & sunset_blurry should be grouped into a burst with sharp recommended
    groups_res = client.get(f"/api/groups/trip/{trip_id}").json()
    bursts = [g for g in groups_res["groups"] if g["group_type"] == "burst"]
    assert len(bursts) == 1
    burst = bursts[0]
    assert len(burst["photos"]) == 2

    rec_photo = next(p for p in burst["photos"] if p["is_recommended"])
    assert rec_photo["original_filename"] == "sunset_sharp.jpg"

    # 5. Select best photo in burst & confirm feedback learning ran
    sel_res = client.post(
        f"/api/groups/{burst['id']}/select-best",
        json={"photo_id": rec_photo["id"], "learn": True},
    )
    assert sel_res.status_code == 200
    assert sel_res.json()["learned_applied"] is True
    assert sel_res.json()["preference_profile"]["feedback_count"] >= 1

    # 6. Finalize non-destructively: kept -> Curated/, rejected -> Archive/
    fin_res = client.post(f"/api/trips/{trip_id}/finalize", json={})
    assert fin_res.status_code == 200
    fin = fin_res.json()
    assert fin["kept_exported"] == 2  # sharp sunset + forest
    assert fin["archived_moved"] == 1  # blurry sunset
    assert Path(fin["curated_dir"]).exists()
    assert Path(fin["archive_dir"]).exists()

    # 7. Verify archived photo can be listed and restored non-destructively
    archived = client.get(f"/api/trips/{trip_id}/archived").json()
    assert len(archived) == 1
    assert archived[0]["original_filename"] == "sunset_blurry.jpg"

    restore_res = client.post(f"/api/trips/{trip_id}/restore", json={"photo_ids": [archived[0]["id"]]})
    assert restore_res.status_code == 200
    assert restore_res.json()["restored"] == 1
    assert client.get(f"/api/trips/{trip_id}/archived").json() == []


def test_mac_folder_import(tmp_path: Path, monkeypatch):
    client = _setup_isolated_env(tmp_path, monkeypatch)

    source_dir = tmp_path / "mac_photos"
    source_dir.mkdir()
    (source_dir / "img1.jpg").write_bytes(_render_scene_forest())
    (source_dir / "img2.jpg").write_bytes(_render_scene_sunset())

    res = client.post(
        "/api/sync/import-folder",
        json={"trip_id": 1, "folder_path": str(source_dir), "recursive": True},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["imported"] == 2
    assert data["skipped_duplicates"] == 0
