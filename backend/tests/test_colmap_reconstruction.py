"""Tests for COLMAP availability, media preparation, and SfM reconstruction jobs."""

from collections.abc import Iterator
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
import subprocess
from unittest.mock import MagicMock, patch
from uuid import uuid4

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.services.colmap_service import (
    ColmapPipelineError,
    build_colmap_command,
    validate_sparse_reconstruction,
)
from backend.app.services.storage_service import atomic_write_json


def _encode_test_jpeg(width: int = 160, height: int = 120, seed: int = 0) -> bytes:
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, size=(height, width, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _create_test_avi(path: Path, frame_count: int = 12, fps: float = 4.0) -> bytes:
    """Create a valid AVI video with visually distinct frames for OpenCV extraction tests."""
    fourcc = cv2.VideoWriter.fourcc("M", "J", "P", "G")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (128, 96))
    assert writer.isOpened()
    try:
        for idx in range(frame_count):
            frame = np.zeros((96, 128, 3), dtype=np.uint8)
            frame[:, :] = ((idx * 37) % 255, (idx * 73) % 255, (idx * 113) % 255)
            cv2.rectangle(frame, (idx * 8, 16), (idx * 8 + 24, 72), (255, 255, 255), -1)
            writer.write(frame)
    finally:
        writer.release()
    return path.read_bytes()


def _write_fake_colmap_binary_model(model_dir: Path, cameras: int, images: int, points: int) -> None:
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "cameras.bin").write_bytes(struct.pack("<Q", cameras) + b"\x00" * 16)
    (model_dir / "images.bin").write_bytes(struct.pack("<Q", images) + b"\x00" * 16)
    (model_dir / "points3D.bin").write_bytes(struct.pack("<Q", points) + b"\x00" * 16)


@pytest.fixture()
def recon_settings(tmp_path: Path) -> Settings:
    """Provide isolated Settings for reconstruction tests."""
    return Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "reconstruction" / "colmap",
        colmap_executable="colmap",
        colmap_use_gpu=False,
        colmap_max_image_size=128,
        colmap_video_frame_interval=0.25,
        colmap_max_video_frames=3,
        colmap_min_images=3,
        colmap_num_threads=2,
        colmap_process_timeout_seconds=30,
    )


@pytest.fixture()
def recon_client(recon_settings: Settings) -> Iterator[TestClient]:
    """Yield a TestClient configured with isolated temporary storage and workspace."""
    app = create_app(settings=recon_settings)
    with TestClient(app) as client:
        yield client


def _create_project_and_upload_images(
    client: TestClient,
    count: int = 3,
    width: int = 160,
    height: int = 120,
) -> tuple[str, list[dict]]:
    proj_resp = client.post("/api/v1/projects", json={"name": "SfM Test"})
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["project_id"]

    files = [
        ("files", (f"view_{i}.jpg", _encode_test_jpeg(width, height, seed=i), "image/jpeg"))
        for i in range(count)
    ]
    up_resp = client.post(f"/api/v1/projects/{project_id}/uploads", files=files)
    assert up_resp.status_code == 201
    return project_id, up_resp.json()["files"]


def test_colmap_status_available_and_missing(tmp_path: Path) -> None:
    """Verify COLMAP availability detection and safe reporting when missing."""
    missing_settings = Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "colmap",
        colmap_executable=r"C:\nonexistent\secret_dir\colmap_missing.exe",
    )
    with TestClient(create_app(settings=missing_settings)) as client:
        resp = client.get("/api/v1/system/colmap-status")
        assert resp.status_code == 200
        body = resp.json()
        assert body["available"] is False
        assert body["executable"] == "colmap_missing.exe"
        assert "secret_dir" not in json.dumps(body)
        assert body["gpu_enabled"] is False

    present_settings = Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "colmap",
        colmap_executable="colmap",
    )
    fake_proc = subprocess.CompletedProcess(
        args=["colmap", "-h"],
        returncode=0,
        stdout="COLMAP 3.9.1 -- Structure-from-Motion and Multi-View Stereo\n",
        stderr="",
    )
    with (
        patch("backend.app.services.colmap_service.shutil.which", return_value=r"C:\Program Files\COLMAP\colmap.exe"),
        patch("backend.app.services.colmap_service.subprocess.run", return_value=fake_proc),
        TestClient(create_app(settings=present_settings)) as client,
    ):
        resp = client.get("/api/v1/system/colmap-status")
        assert resp.status_code == 200
        body = resp.json()
        assert body["available"] is True
        assert body["version"] == "3.9.1"
        assert "Program Files" not in json.dumps(body)


def test_end_to_end_mocked_reconstruction_with_resizing_and_corrupted_image(
    recon_client: TestClient,
    recon_settings: Settings,
) -> None:
    """Verify image prep, resizing, corrupted image tolerance, mocked COLMAP, and result."""
    proj_resp = recon_client.post("/api/v1/projects", json={"name": "Bracket"})
    project_id = proj_resp.json()["project_id"]

    # 3 valid oversized images (320x160 -> resized to 128x64) + 1 corrupted JPEG (valid header, bad payload)
    corrupted_jpg = b"\xff\xd8\xff\xe0CORRUPTED_BYTES_NOT_DECODABLE"
    up_resp = recon_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[
            ("files", ("v1.jpg", _encode_test_jpeg(320, 160, seed=1), "image/jpeg")),
            ("files", ("v2.jpg", _encode_test_jpeg(320, 160, seed=2), "image/jpeg")),
            ("files", ("v3.jpg", _encode_test_jpeg(320, 160, seed=3), "image/jpeg")),
            ("files", ("broken.jpg", corrupted_jpg, "image/jpeg")),
        ],
    )
    assert up_resp.status_code == 201

    recorded_commands: list[list[str]] = []

    def fake_popen(args: list[str], **_kwargs: object) -> MagicMock:
        recorded_commands.append(args)
        stage = args[1]
        if stage == "feature_extractor":
            db_idx = args.index("--database_path") + 1
            Path(args[db_idx]).write_bytes(b"SQLite format 3\x00")
        elif stage == "mapper":
            out_idx = args.index("--output_path") + 1
            _write_fake_colmap_binary_model(Path(args[out_idx]) / "0", cameras=1, images=3, points=420)

        proc = MagicMock()
        proc.returncode = 0
        proc.communicate.return_value = (f"{stage} ok\n", "")
        return proc

    with (
        patch("backend.app.services.colmap_service.shutil.which", return_value="colmap"),
        patch("backend.app.services.colmap_service.subprocess.Popen", side_effect=fake_popen),
    ):
        start_resp = recon_client.post(f"/api/v1/projects/{project_id}/reconstructions")
        assert start_resp.status_code == 202
        initial_job = start_resp.json()
        job_id = initial_job["job_id"]
        assert initial_job["status"] == "queued"

    # Verify CLI arguments enforce CPU-only defaults (COLMAP 4.x FeatureExtraction/FeatureMatching)
    assert [cmd[1] for cmd in recorded_commands] == [
        "feature_extractor",
        "exhaustive_matcher",
        "mapper",
    ]
    assert "--FeatureExtraction.use_gpu" in recorded_commands[0]
    assert recorded_commands[0][recorded_commands[0].index("--FeatureExtraction.use_gpu") + 1] == "0"
    assert "--FeatureMatching.use_gpu" in recorded_commands[1]
    assert recorded_commands[1][recorded_commands[1].index("--FeatureMatching.use_gpu") + 1] == "0"

    # Verify persisted job status & image preparation details
    job_resp = recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/{job_id}")
    assert job_resp.status_code == 200
    job_data = job_resp.json()
    assert job_data["status"] == "completed"
    assert job_data["input_image_count"] == 4
    assert job_data["prepared_image_count"] == 3

    # Verify resized images in workspace preserve aspect ratio (320x160 -> 128x64)
    prepared_dir = recon_settings.resolved_colmap_workspace_dir / project_id / job_id / "images"
    prepared_files = sorted(prepared_dir.glob("img_*.jpg"))
    assert len(prepared_files) == 3
    sample_img = cv2.imread(str(prepared_files[0]))
    assert sample_img is not None
    assert sample_img.shape[:2] == (64, 128)

    # Verify original uploads remain untouched
    uploads_dir = recon_settings.resolved_storage_dir / "projects" / project_id / "uploads" / "images"
    assert len(list(uploads_dir.iterdir())) == 4

    # Verify result endpoint & no absolute paths leaked
    result_resp = recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/{job_id}/result")
    assert result_resp.status_code == 200
    result_data = result_resp.json()
    assert result_data["num_cameras"] == 1
    assert result_data["num_registered_images"] == 3
    assert result_data["num_sparse_points"] == 420
    assert result_data["format"] == "binary"
    assert str(recon_settings.resolved_colmap_workspace_dir) not in json.dumps(result_data)


def test_video_frame_extraction_and_frame_limit(
    recon_client: TestClient,
    recon_settings: Settings,
    tmp_path: Path,
) -> None:
    """Verify video frame extraction respects frame cap and feeds reconstruction."""
    proj_resp = recon_client.post("/api/v1/projects", json={"name": "Turntable Video"})
    project_id = proj_resp.json()["project_id"]

    avi_bytes = _create_test_avi(tmp_path / "sample.avi", frame_count=12, fps=4.0)
    up_resp = recon_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[("files", ("turntable.avi", avi_bytes, "video/x-msvideo"))],
    )
    assert up_resp.status_code == 201

    def fake_popen(args: list[str], **_kwargs: object) -> MagicMock:
        if args[1] == "mapper":
            out_idx = args.index("--output_path") + 1
            _write_fake_colmap_binary_model(Path(args[out_idx]) / "0", cameras=1, images=3, points=150)
        proc = MagicMock()
        proc.returncode = 0
        proc.communicate.return_value = ("ok\n", "")
        return proc

    with (
        patch("backend.app.services.colmap_service.shutil.which", return_value="colmap"),
        patch("backend.app.services.colmap_service.subprocess.Popen", side_effect=fake_popen),
    ):
        start_resp = recon_client.post(f"/api/v1/projects/{project_id}/reconstructions")
        assert start_resp.status_code == 202
        job_id = start_resp.json()["job_id"]

    job_data = recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/{job_id}").json()
    assert job_data["status"] == "completed"
    assert job_data["extracted_video_frame_count"] == 3

    prepared_dir = recon_settings.resolved_colmap_workspace_dir / project_id / job_id / "images"
    extracted_files = sorted(prepared_dir.glob("vid_01_frame_*.jpg"))
    assert len(extracted_files) == 3


def test_missing_colmap_and_process_failure_handling(
    recon_client: TestClient,
) -> None:
    """Verify jobs transition to failed cleanly when COLMAP is missing or fails."""
    project_id, _ = _create_project_and_upload_images(recon_client, count=3)

    # Case 1: COLMAP executable missing
    with patch("backend.app.services.colmap_service.shutil.which", return_value=None):
        start_resp = recon_client.post(f"/api/v1/projects/{project_id}/reconstructions")
        assert start_resp.status_code == 202
        job_id = start_resp.json()["job_id"]

    failed_job = recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/{job_id}").json()
    assert failed_job["status"] == "failed"
    assert "unavailable" in failed_job["error_message"].lower()

    result_resp = recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/{job_id}/result")
    assert result_resp.status_code == 422
    assert "unavailable" in result_resp.json()["detail"].lower()

    # Case 2: COLMAP subprocess fails with non-zero exit code
    def failing_popen(args: list[str], **_kwargs: object) -> MagicMock:
        proc = MagicMock()
        proc.returncode = 1
        proc.communicate.return_value = ("", "ERROR: Failed to match features")
        return proc

    with (
        patch("backend.app.services.colmap_service.shutil.which", return_value="colmap"),
        patch("backend.app.services.colmap_service.subprocess.Popen", side_effect=failing_popen),
    ):
        start_resp_2 = recon_client.post(f"/api/v1/projects/{project_id}/reconstructions")
        assert start_resp_2.status_code == 202
        job_id_2 = start_resp_2.json()["job_id"]

    failed_job_2 = recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/{job_id_2}").json()
    assert failed_job_2["status"] == "failed"
    assert "feature_extraction" in failed_job_2["error_message"]

    # Case 3: Job listing preserves history
    list_resp = recon_client.get(f"/api/v1/projects/{project_id}/reconstructions")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 2


def test_timeout_cleanup_on_hung_colmap(recon_settings: Settings) -> None:
    """Verify hung COLMAP subprocess is killed on timeout and job fails cleanly."""
    with TestClient(create_app(settings=recon_settings)) as client:
        project_id, _ = _create_project_and_upload_images(client, count=3)

        # Create job directly without running background task yet, then invoke runner
        proc_mock = MagicMock()
        proc_mock.communicate.side_effect = [
            subprocess.TimeoutExpired(cmd=["colmap"], timeout=30),
            ("", ""),
        ]
        with (
            patch("backend.app.services.colmap_service.shutil.which", return_value="colmap"),
            patch("backend.app.services.colmap_service.subprocess.Popen", return_value=proc_mock),
        ):
            resp = client.post(f"/api/v1/projects/{project_id}/reconstructions")
            job_id = resp.json()["job_id"]

        proc_mock.kill.assert_called_once()
        job = client.get(f"/api/v1/projects/{project_id}/reconstructions/{job_id}").json()
        assert job["status"] == "failed"
        assert "timed out" in job["error_message"].lower()


def test_concurrent_job_protection_and_unfinished_result_conflict(
    recon_client: TestClient,
    recon_settings: Settings,
) -> None:
    """Verify active job blocks concurrent starts and unfinished job returns 409 on result."""
    project_id, _ = _create_project_and_upload_images(recon_client, count=3)
    active_job_id = str(uuid4())
    meta_file = (
        recon_settings.resolved_storage_dir
        / "projects"
        / project_id
        / "metadata"
        / "reconstructions.json"
    )
    atomic_write_json(
        meta_file,
        [
            {
                "job_id": active_job_id,
                "project_id": project_id,
                "status": "feature_extraction",
                "stage": "feature_extraction",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "started_at": datetime.now(timezone.utc).isoformat(),
                "completed_at": None,
                "input_image_count": 3,
                "extracted_video_frame_count": 0,
                "prepared_image_count": 3,
                "workspace_relative_path": f"{project_id}/{active_job_id}",
                "sparse_output_relative_path": None,
                "summary": None,
                "error_message": None,
            }
        ],
    )

    conflict_resp = recon_client.post(f"/api/v1/projects/{project_id}/reconstructions")
    assert conflict_resp.status_code == 409

    unfinished_resp = recon_client.get(
        f"/api/v1/projects/{project_id}/reconstructions/{active_job_id}/result"
    )
    assert unfinished_resp.status_code == 409


def test_invalid_ids_and_output_validation(
    recon_client: TestClient,
    tmp_path: Path,
) -> None:
    """Verify invalid project/job IDs and sparse output validation edge cases."""
    missing_proj = str(uuid4())
    missing_job = str(uuid4())

    assert recon_client.post(f"/api/v1/projects/{missing_proj}/reconstructions").status_code == 404
    assert recon_client.get(f"/api/v1/projects/{missing_proj}/reconstructions").status_code == 404
    assert recon_client.get("/api/v1/projects/bad-uuid/reconstructions").status_code == 422

    project_id, _ = _create_project_and_upload_images(recon_client, count=3)
    assert (
        recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/{missing_job}").status_code
        == 404
    )
    assert (
        recon_client.get(f"/api/v1/projects/{project_id}/reconstructions/not-a-uuid").status_code
        == 422
    )

    # Validate output rejection when sparse directory has no valid model
    empty_sparse = tmp_path / "empty_sparse"
    empty_sparse.mkdir()
    with pytest.raises(ColmapPipelineError):
        validate_sparse_reconstruction(empty_sparse, "proj/job/sparse")

    # Validate text model parsing too
    text_sparse = tmp_path / "text_sparse"
    model_0 = text_sparse / "0"
    model_0.mkdir(parents=True)
    (model_0 / "cameras.txt").write_text("# comment\n1 SIMPLE_PINHOLE 100 100 50 50 50\n", encoding="utf-8")
    (model_0 / "images.txt").write_text(
        "# comment\n1 1 0 0 0 0 0 0 1 a.jpg\n0 0 1\n2 1 0 0 0 0 0 0 1 b.jpg\n0 0 1\n",
        encoding="utf-8",
    )
    (model_0 / "points3D.txt").write_text("# comment\n1 0 0 0 255 255 255 0.1 1 0 2 0\n", encoding="utf-8")
    summary = validate_sparse_reconstruction(text_sparse, "proj/job/sparse")
    assert summary.format == "text"
    assert summary.num_cameras == 1
    assert summary.num_registered_images == 2
    assert summary.num_sparse_points == 1


def test_windows_bat_command_wrapper_and_posix_passthrough() -> None:
    """Verify .bat launchers wrap with cmd.exe /d /c on Windows while binaries pass directly."""
    with patch("backend.app.services.colmap_service.os.name", "nt"):
        bat_cmd = build_colmap_command(r"D:\Tools\COLMAP\COLMAP.bat", ["-h"])
        assert bat_cmd[1:4] == ["/d", "/c", r"D:\Tools\COLMAP\COLMAP.bat"]
        assert bat_cmd[4:] == ["-h"]

        exe_cmd = build_colmap_command(r"D:\Tools\COLMAP\bin\colmap.exe", ["-h"])
        assert exe_cmd == [r"D:\Tools\COLMAP\bin\colmap.exe", "-h"]

    with patch("backend.app.services.colmap_service.os.name", "posix"):
        linux_cmd = build_colmap_command("/usr/bin/colmap", ["-h"])
        assert linux_cmd == ["/usr/bin/colmap", "-h"]
