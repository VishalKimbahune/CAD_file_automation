"""Tests for video keyframe extraction, scene classification, and indoor room architecture."""

from collections.abc import Iterator
from pathlib import Path
import struct
from unittest.mock import MagicMock, patch

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.services.architectural_service import analyze_indoor_room_geometry


def _make_video_avi(
    path: Path,
    frame_count: int = 16,
    fps: float = 8.0,
    duplicate_tail: int = 4,
) -> bytes:
    """Create a real AVI test clip with moving textured rectangles and a static duplicate tail."""
    fourcc = cv2.VideoWriter.fourcc("M", "J", "P", "G")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (160, 120))
    assert writer.isOpened()
    rng = np.random.default_rng(7)
    base_bg = rng.integers(30, 80, size=(120, 160, 3), dtype=np.uint8)
    try:
        static_frame = None
        for idx in range(frame_count):
            if idx >= frame_count - duplicate_tail and static_frame is not None:
                writer.write(static_frame)
                continue
            frame = base_bg.copy()
            x = (idx * 9) % 110
            cv2.rectangle(frame, (x, 20), (x + 36, 95), (235, 220, 180), -1)
            cv2.line(frame, (x, 20), (x + 36, 95), (20, 20, 20), 2)
            static_frame = frame.copy()
            writer.write(frame)
    finally:
        writer.release()
    return path.read_bytes()


def _write_minimal_sparse_model(model_dir: Path, cameras: int = 1, images: int = 6, points: int = 80) -> None:
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "cameras.bin").write_bytes(struct.pack("<Q", cameras) + b"\x00" * 16)
    (model_dir / "images.bin").write_bytes(struct.pack("<Q", images) + b"\x00" * 16)
    (model_dir / "points3D.bin").write_bytes(struct.pack("<Q", points) + b"\x00" * 16)


@pytest.fixture()
def vr_settings(tmp_path: Path) -> Settings:
    return Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "reconstruction" / "colmap",
        pointcloud_workspace_dir=tmp_path / "reconstruction" / "pointcloud",
        mesh_workspace_dir=tmp_path / "reconstruction" / "mesh",
        geometry_workspace_dir=tmp_path / "geometry",
        colmap_executable="colmap",
        colmap_max_image_size=320,
        colmap_video_frame_interval=0.25,
        colmap_max_video_frames=10,
        colmap_min_images=3,
        colmap_num_threads=2,
        colmap_process_timeout_seconds=30,
    )


@pytest.fixture()
def vr_client(vr_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings=vr_settings)) as client:
        yield client


def test_video_keyframe_extraction_dedup_thumbnails_and_sequential_room_routing(
    vr_client: TestClient,
    vr_settings: Settings,
    tmp_path: Path,
) -> None:
    """Verify video decoding, timestamp/thumbnail capture, and room sequential COLMAP routing."""
    proj = vr_client.post(
        "/api/v1/projects",
        json={"name": "Living Room Sweep", "description": "Subject type: Room / Indoor Space"},
    )
    assert proj.status_code == 201
    pid = proj.json()["project_id"]

    avi_bytes = _make_video_avi(tmp_path / "room_sweep.avi", frame_count=20, fps=8.0, duplicate_tail=4)
    up = vr_client.post(
        f"/api/v1/projects/{pid}/uploads",
        files=[("files", ("room_sweep.avi", avi_bytes, "video/x-msvideo"))],
    )
    assert up.status_code == 201

    recorded_cmds: list[list[str]] = []

    def fake_popen(args: list[str], **_kwargs: object) -> MagicMock:
        recorded_cmds.append(args)
        stage = args[1]
        if stage == "feature_extractor":
            db_idx = args.index("--database_path") + 1
            Path(args[db_idx]).write_bytes(b"SQLite format 3\x00")
        elif stage == "mapper":
            out_idx = args.index("--output_path") + 1
            _write_minimal_sparse_model(Path(args[out_idx]) / "0", cameras=1, images=8, points=90)
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate.return_value = (f"{stage} ok\n", "")
        return proc

    with (
        patch("backend.app.services.colmap_service.shutil.which", return_value="colmap"),
        patch("backend.app.services.colmap_service.subprocess.Popen", side_effect=fake_popen),
    ):
        res = vr_client.post(f"/api/v1/projects/{pid}/reconstructions")
        assert res.status_code == 202
        job_id = res.json()["job_id"]

    # Confirm video room used single_camera + sequential_matcher automatically
    assert [cmd[1] for cmd in recorded_cmds] == [
        "feature_extractor",
        "sequential_matcher",
        "mapper",
    ]
    assert "--ImageReader.single_camera" in recorded_cmds[0]

    job = vr_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}").json()
    assert job["status"] == "completed"
    assert job["extracted_video_frame_count"] >= 3

    prep_resp = vr_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}/prepared-images")
    assert prep_resp.status_code == 200
    images_meta = prep_resp.json()["images"]
    assert len(images_meta) == job["extracted_video_frame_count"]
    assert all(m["kind"] == "video_frame" and m["timestamp_ms"] is not None for m in images_meta)

    first_name = images_meta[0]["filename"]
    thumb_resp = vr_client.get(
        f"/api/v1/projects/{pid}/reconstructions/{job_id}/prepared-images/{first_name}?thumbnail=true"
    )
    assert thumb_resp.status_code == 200
    assert thumb_resp.content.startswith(b"\xff\xd8\xff")

    analysis_resp = vr_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}/media-analysis")
    assert analysis_resp.status_code == 200
    body = analysis_resp.json()
    assert body["scene_classification"]["category"] == "indoor_room"
    assert body["prepared_media"]["video_diagnostics"][0]["decoded_frames"] == 20
    assert body["prepared_media"]["video_diagnostics"][0]["rejected_duplicate_count"] >= 1


def test_corrupted_video_reports_clear_diagnostic_error(
    vr_client: TestClient,
) -> None:
    """Verify corrupted video uploads fail preparation cleanly with diagnostic details."""
    proj = vr_client.post("/api/v1/projects", json={"name": "Broken Video"})
    pid = proj.json()["project_id"]

    corrupted_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 128
    up = vr_client.post(
        f"/api/v1/projects/{pid}/uploads",
        files=[("files", ("broken.mp4", corrupted_mp4, "video/mp4"))],
    )
    assert up.status_code == 201

    with patch("backend.app.services.colmap_service.shutil.which", return_value="colmap"):
        res = vr_client.post(f"/api/v1/projects/{pid}/reconstructions")
        assert res.status_code == 202
        job_id = res.json()["job_id"]

    job = vr_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}").json()
    assert job["status"] == "failed"
    assert "insufficient usable images" in job["error_message"].lower()


def test_architectural_room_analyzer_detects_floor_ceiling_walls_and_fixtures(
    tmp_path: Path,
) -> None:
    """Verify indoor room extraction recovers floor, ceiling, walls, openings, and furniture cleanly."""
    rng = np.random.default_rng(12)
    # Construct synthetic room: X in [0, 5], Y in [0, 4], Z in [0, 2.8] (Y-down -> Z up handled)
    floor_xy = rng.uniform([0.0, 0.0], [5.0, 4.0], size=(450, 2))
    floor_pts = np.column_stack([floor_xy, np.full(450, 0.0)])

    ceil_xy = rng.uniform([0.0, 0.0], [5.0, 4.0], size=(350, 2))
    ceil_pts = np.column_stack([ceil_xy, np.full(350, 2.8)])

    # Wall 1 along X=0 (leave door gap Y in [1.8, 2.7], Z in [0.0, 2.1])
    w1_yz = rng.uniform([0.0, 0.0], [4.0, 2.8], size=(420, 2))
    door_mask = (w1_yz[:, 0] >= 1.7) & (w1_yz[:, 0] <= 2.7) & (w1_yz[:, 1] <= 2.1)
    w1_yz = w1_yz[~door_mask]
    w1_pts = np.column_stack([np.zeros(len(w1_yz)), w1_yz[:, 0], w1_yz[:, 1]])

    # Wall 2 along Y=0
    w2_xz = rng.uniform([0.0, 0.0], [5.0, 2.8], size=(320, 2))
    w2_pts = np.column_stack([w2_xz[:, 0], np.zeros(len(w2_xz)), w2_xz[:, 1]])

    # Interior table/fixture cluster centered at (2.5, 2.0, 0.7)
    fixture_pts = rng.uniform([2.0, 1.5, 0.4], [3.0, 2.4, 0.9], size=(120, 3))

    room_pts = np.vstack([floor_pts, ceil_pts, w1_pts, w2_pts, fixture_pts])
    # Convert to COLMAP-like Y-down orientation (world up = -Y_colmap)
    colmap_pts = np.column_stack([room_pts[:, 0], -room_pts[:, 2], room_pts[:, 1]])

    from uuid import uuid4

    report = analyze_indoor_room_geometry(
        project_id=uuid4(),
        reconstruction_job_id=uuid4(),
        points_xyz=colmap_pts,
        data_basis="sparse_sfm_relative_scale",
        scale_calibrated=False,
        output_dir=tmp_path,
    )

    assert report["scene_type"] == "indoor_room"
    assert report["scale_calibrated"] is False
    assert report["units"] == "unknown"
    assert report["floor"] is not None
    assert report["ceiling"] is not None
    assert len(report["walls"]) >= 2
    assert len(report["furniture_or_fixture_clusters"]) >= 1
    assert any("uncalibrated" in w.lower() for w in report["warnings"])
