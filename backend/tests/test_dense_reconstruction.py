"""Tests for Step 12 modular dense 3D reconstruction (MVS), readiness, and artifact delivery."""

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
import struct
import subprocess
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import numpy as np
import open3d as o3d
import pytest
import trimesh

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.services.storage_service import (
    atomic_write_json,
    ensure_colmap_job_directories,
    ensure_dense_job_directories,
    get_colmap_job_paths,
    get_dense_job_paths,
)


@pytest.fixture()
def dense_settings(tmp_path: Path) -> Settings:
    """Provide isolated Settings for Step 12 dense MVS tests."""
    return Settings(
        storage_dir=tmp_path / "storage",
        colmap_executable="colmap",
        colmap_workspace_dir=tmp_path / "reconstruction" / "colmap",
        dense_workspace_dir=tmp_path / "reconstruction" / "dense",
        pointcloud_workspace_dir=tmp_path / "reconstruction" / "pointcloud",
        mesh_workspace_dir=tmp_path / "reconstruction" / "mesh",
        geometry_workspace_dir=tmp_path / "geometry",
    )


@pytest.fixture()
def dense_client(dense_settings: Settings) -> Iterator[TestClient]:
    """Yield FastAPI TestClient wired to isolated dense MVS storage."""
    with TestClient(create_app(settings=dense_settings)) as client:
        yield client


def _create_project(client: TestClient, name: str = "Dense Test Project") -> str:
    resp = client.post("/api/v1/projects", json={"name": name})
    assert resp.status_code == 201
    return resp.json()["project_id"]


def _seed_sparse_reconstruction(
    settings: Settings,
    project_id: str,
    input_images: int,
    registered_cameras: int,
    sparse_points: int,
) -> str:
    """Create a realistic synthetic completed sparse COLMAP model on disk."""
    job_id = str(uuid4())
    paths = get_colmap_job_paths(settings, UUID(project_id), UUID(job_id))
    ensure_colmap_job_directories(paths)

    for idx in range(1, input_images + 1):
        (paths.images / f"img_{idx:04d}.jpg").write_bytes(b"\xff\xd8\xff\xe0MOCKJPEG")

    model_dir = paths.sparse / "0"
    model_dir.mkdir(parents=True, exist_ok=True)
    (model_dir / "cameras.bin").write_bytes(struct.pack("<Q", registered_cameras) + b"\x00" * 32)

    img_bin = bytearray(struct.pack("<Q", registered_cameras))
    for idx in range(1, registered_cameras + 1):
        img_bin.extend(struct.pack("<I7dI", idx, 1.0, 0.0, 0.0, 0.0, float(idx), 0.0, 0.0, 1))
        img_bin.extend(f"img_{idx:04d}.jpg\x00".encode("ascii"))
        img_bin.extend(struct.pack("<Q", 0))
    (model_dir / "images.bin").write_bytes(bytes(img_bin))

    pts_bin = bytearray(struct.pack("<Q", sparse_points))
    for idx in range(1, sparse_points + 1):
        pts_bin.extend(
            struct.pack("<QdddBBBdQ", idx, float(idx) * 0.1, 0.0, 0.0, 180, 190, 200, 0.2, 0)
        )
    (model_dir / "points3D.bin").write_bytes(bytes(pts_bin))

    meta_file = settings.resolved_storage_dir / "projects" / project_id / "metadata" / "reconstructions.json"
    atomic_write_json(
        meta_file,
        [
            {
                "job_id": job_id,
                "project_id": project_id,
                "engine": "colmap",
                "engine_kind": "traditional_sfm",
                "status": "completed",
                "stage": "completed",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "input_image_count": input_images,
                "extracted_video_frame_count": 0,
                "prepared_image_count": input_images,
                "workspace_relative_path": paths.workspace_relative_path,
                "sparse_output_relative_path": paths.sparse_relative_path,
                "error_message": None,
            }
        ],
    )
    return job_id


def test_dense_engines_capability_detection_nocuda_and_openmvs(
    dense_client: TestClient,
) -> None:
    """Verify capability endpoint distinguishes no-CUDA COLMAP vs CUDA COLMAP and OpenMVS."""
    def _mock_nocuda_run(cmd, **kwargs):
        joined = " ".join(str(x) for x in cmd)
        if "image_undistorter" in joined or "stereo_fusion" in joined or "patch_match_stereo" in joined:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout="COLMAP 4.2.1 (Commit bd1fcf6 on 2026-09-29 without GPU support)\n--help",
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="missing")

    with (
        patch("backend.app.services.dense_engines.colmap_mvs_engine.resolve_colmap_executable", return_value="D:/Tools/COLMAP/COLMAP.bat"),
        patch("backend.app.services.dense_engines.openmvs_engine.resolve_colmap_executable", return_value="D:/Tools/COLMAP/COLMAP.bat"),
        patch("backend.app.services.dense_engines.openmvs_engine._resolve_openmvs_tool", return_value=None),
        patch("backend.app.services.dense_engines.colmap_mvs_engine.subprocess.run", side_effect=_mock_nocuda_run),
    ):
        resp = dense_client.get("/api/v1/system/dense-engines")
        assert resp.status_code == 200
        data = resp.json()
        assert data["recommended_engine"] is None
        colmap_cap = next(e for e in data["engines"] if e["engine_id"] == "colmap_mvs")
        assert colmap_cap["supports_undistortion"] is True
        assert colmap_cap["supports_fusion"] is True
        assert colmap_cap["supports_depth_estimation"] is False
        assert colmap_cap["cuda_built"] is False
        assert colmap_cap["can_run_dense"] is False

        openmvs_cap = next(e for e in data["engines"] if e["engine_id"] == "openmvs")
        assert openmvs_cap["cpu_capable"] is True
        assert openmvs_cap["can_run_dense"] is False
        assert len(openmvs_cap["installation_requirements"]) >= 1

    def _mock_cuda_run(cmd, **kwargs):
        return subprocess.CompletedProcess(
            cmd,
            0,
            stdout="COLMAP 4.2.1 (with CUDA)\n--help",
            stderr="",
        )

    with (
        patch("backend.app.services.dense_engines.colmap_mvs_engine.resolve_colmap_executable", return_value="/usr/bin/colmap"),
        patch("backend.app.services.dense_engines.openmvs_engine.resolve_colmap_executable", return_value="/usr/bin/colmap"),
        patch("backend.app.services.dense_engines.openmvs_engine._resolve_openmvs_tool", return_value=None),
        patch("backend.app.services.dense_engines.colmap_mvs_engine.subprocess.run", side_effect=_mock_cuda_run),
    ):
        resp_cuda = dense_client.get("/api/v1/system/dense-engines")
        assert resp_cuda.status_code == 200
        assert resp_cuda.json()["recommended_engine"] == "colmap_mvs"
        colmap_cuda = next(e for e in resp_cuda.json()["engines"] if e["engine_id"] == "colmap_mvs")
        assert colmap_cuda["cuda_built"] is True
        assert colmap_cuda["can_run_dense"] is True


def test_sparse_readiness_rejects_weak_3view_71pt_sparse_model(
    dense_client: TestClient,
    dense_settings: Settings,
) -> None:
    """Verify insufficient 3-view / 71-point sparse reconstruction is flagged and blocked."""
    pid = _create_project(dense_client, "Weak Coverage Test")
    sparse_id = _seed_sparse_reconstruction(
        dense_settings, pid, input_images=8, registered_cameras=3, sparse_points=71
    )

    resp = dense_client.get(f"/api/v1/projects/{pid}/reconstructions/{sparse_id}/dense-readiness")
    assert resp.status_code == 200
    body = resp.json()
    assert body["suitable_for_dense"] is False
    assert body["input_photographs"] == 8
    assert body["registered_cameras"] == 3
    assert body["rejected_or_unregistered_photographs"] == 5
    assert body["sparse_point_count"] == 71
    assert len(body["blocking_reasons"]) == 2
    assert len(body["recommendations"]) >= 1

    # Attempting to start dense MVS must fail honestly with 422
    start_resp = dense_client.post(
        f"/api/v1/projects/{pid}/dense-reconstructions",
        json={"source_reconstruction_job_id": sparse_id},
    )
    assert start_resp.status_code == 422


def test_dense_mvs_pipeline_execution_persistence_artifact_delivery_and_scale_preservation(
    dense_client: TestClient,
    dense_settings: Settings,
) -> None:
    """Verify full mocked CUDA MVS pipeline, metadata, artifact PLY, and scale preservation."""
    pid = _create_project(dense_client, "Dense Full Pipeline")
    sparse_id = _seed_sparse_reconstruction(
        dense_settings, pid, input_images=6, registered_cameras=5, sparse_points=240
    )

    # Known non-origin bounding box box at center [10.0, -5.0, 2.5] with extent [2.0, 1.0, 0.5]
    box = trimesh.creation.box(extents=[2.0, 1.0, 0.5])
    box.apply_translation([10.0, -5.0, 2.5])
    pts = np.asarray(box.vertices, dtype=np.float64)
    # Subdivide/sample densely so dense_point_count > sparse_point_count * 2
    sampled, _ = trimesh.sample.sample_surface(box, 1200)
    all_pts = np.vstack([pts, sampled])
    expected_pcd = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(all_pts))
    expected_pcd.colors = o3d.utility.Vector3dVector(
        np.tile(np.array([[0.2, 0.6, 0.9]]), (len(all_pts), 1))
    )

    def _mock_cuda_help(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="COLMAP 4.2.1 (with CUDA)\n--help", stderr="")

    class _MockPopen:
        def __init__(self, args, **kwargs):
            self.args = [str(a) for a in args]
            self.returncode = 0

        def communicate(self, timeout=None):
            joined = " ".join(self.args)
            if "stereo_fusion" in joined:
                out_idx = self.args.index("--output_path") + 1
                out_ply = Path(self.args[out_idx])
                out_ply.parent.mkdir(parents=True, exist_ok=True)
                o3d.io.write_point_cloud(str(out_ply), expected_pcd)
            return "ok", ""

    with (
        patch("backend.app.services.dense_engines.colmap_mvs_engine.resolve_colmap_executable", return_value="/usr/bin/colmap"),
        patch("backend.app.services.dense_engines.colmap_mvs_engine.subprocess.run", side_effect=_mock_cuda_help),
        patch("backend.app.services.dense_engines.base.subprocess.Popen", side_effect=_MockPopen),
    ):
        post_resp = dense_client.post(
            f"/api/v1/projects/{pid}/dense-reconstructions",
            json={"source_reconstruction_job_id": sparse_id, "options": {"engine": "colmap_mvs"}},
        )
        assert post_resp.status_code == 202
        dense_job_id = post_resp.json()["job_id"]

    job_resp = dense_client.get(f"/api/v1/projects/{pid}/dense-reconstructions/{dense_job_id}")
    assert job_resp.status_code == 200
    job = job_resp.json()
    assert job["status"] == "completed"
    qr = job["quality_report"]
    assert qr["input_photographs"] == 6
    assert qr["registered_cameras"] == 5
    assert qr["rejected_or_unregistered_photographs"] == 1
    assert qr["dense_point_count"] == len(all_pts)
    assert qr["has_colors"] is True
    assert qr["coordinate_frame"] == "sfm_arbitrary_scale"
    assert qr["scale_calibrated"] is False
    assert qr["scale_modified"] is False
    assert np.allclose(qr["bounding_box"]["extent"], [2.0, 1.0, 0.5], atol=1e-4)
    assert np.allclose(qr["bounding_box"]["center"], [10.0, -5.0, 2.5], atol=1e-4)

    file_resp = dense_client.get(f"/api/v1/projects/{pid}/dense-reconstructions/{dense_job_id}/file")
    assert file_resp.status_code == 200
    assert file_resp.content.startswith(b"ply\n")

    check_ply = dense_settings.resolved_storage_dir / "downloaded_dense.ply"
    check_ply.write_bytes(file_resp.content)
    loaded = o3d.io.read_point_cloud(str(check_ply))
    assert len(loaded.points) == len(all_pts)


def test_dense_mvs_failure_timeout_and_cleanup(
    dense_client: TestClient,
    dense_settings: Settings,
) -> None:
    """Verify timeout terminates process tree cleanly, sets failed status, and cleans partial PLY."""
    pid = _create_project(dense_client, "Dense Timeout Test")
    sparse_id = _seed_sparse_reconstruction(
        dense_settings, pid, input_images=5, registered_cameras=5, sparse_points=150
    )

    def _mock_cuda_help(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="COLMAP 4.2.1 (with CUDA)\n--help", stderr="")

    class _HangingPopen:
        def __init__(self, args, **kwargs):
            self.args = [str(a) for a in args]
            self.returncode = 0
            self.pid = 999999

        def communicate(self, timeout=None):
            joined = " ".join(self.args)
            if "patch_match_stereo" in joined:
                raise subprocess.TimeoutExpired(cmd=self.args, timeout=timeout or 1)
            return "ok", ""

        def kill(self):
            pass

    with (
        patch("backend.app.services.dense_engines.colmap_mvs_engine.resolve_colmap_executable", return_value="/usr/bin/colmap"),
        patch("backend.app.services.dense_engines.colmap_mvs_engine.subprocess.run", side_effect=_mock_cuda_help),
        patch("backend.app.services.dense_engines.base.subprocess.Popen", side_effect=_HangingPopen),
        patch("backend.app.services.dense_engines.base._terminate_process_tree") as mock_kill,
    ):
        post_resp = dense_client.post(
            f"/api/v1/projects/{pid}/dense-reconstructions",
            json={"source_reconstruction_job_id": sparse_id},
        )
        assert post_resp.status_code == 202
        dense_job_id = post_resp.json()["job_id"]
        assert mock_kill.called

    job_resp = dense_client.get(f"/api/v1/projects/{pid}/dense-reconstructions/{dense_job_id}")
    assert job_resp.status_code == 200
    assert job_resp.json()["status"] == "failed"
    assert "timed out" in job_resp.json()["error_message"].lower()

    assert (
        dense_client.get(
            f"/api/v1/projects/{pid}/dense-reconstructions/{dense_job_id}/file"
        ).status_code
        == 422
    )


def test_dense_mvs_invalid_ids_and_concurrent_job_protection(
    dense_client: TestClient,
    dense_settings: Settings,
) -> None:
    """Verify invalid UUID checks, conflict protection, and unfinished file HTTP 409."""
    missing = str(uuid4())
    assert dense_client.get(f"/api/v1/projects/{missing}/dense-reconstructions").status_code == 404
    assert dense_client.get("/api/v1/projects/bad-uuid/dense-reconstructions").status_code == 422

    pid = _create_project(dense_client, "Dense Conflict Test")
    sparse_id = _seed_sparse_reconstruction(
        dense_settings, pid, input_images=5, registered_cameras=5, sparse_points=150
    )

    active_job_id = str(uuid4())
    dense_paths = get_dense_job_paths(dense_settings, UUID(pid), UUID(active_job_id))
    ensure_dense_job_directories(dense_paths)
    meta_file = dense_settings.resolved_storage_dir / "projects" / pid / "metadata" / "dense_reconstructions.json"
    atomic_write_json(
        meta_file,
        [
            {
                "job_id": active_job_id,
                "project_id": pid,
                "source_reconstruction_job_id": sparse_id,
                "engine": "colmap_mvs",
                "status": "depth_estimation",
                "stage": "depth_estimation",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "options": {},
                "workspace_relative_path": dense_paths.workspace_relative_path,
            }
        ],
    )

    # Unfinished job -> /file returns 409
    assert (
        dense_client.get(
            f"/api/v1/projects/{pid}/dense-reconstructions/{active_job_id}/file"
        ).status_code
        == 409
    )

    def _mock_cuda_help(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="COLMAP 4.2.1 (with CUDA)\n--help", stderr="")

    # Concurrent dense job start while depth_estimation active -> 409 Conflict
    with (
        patch("backend.app.services.dense_engines.colmap_mvs_engine.resolve_colmap_executable", return_value="/usr/bin/colmap"),
        patch("backend.app.services.dense_engines.colmap_mvs_engine.subprocess.run", side_effect=_mock_cuda_help),
    ):
        conflict_resp = dense_client.post(
            f"/api/v1/projects/{pid}/dense-reconstructions",
            json={"source_reconstruction_job_id": sparse_id},
        )
        assert conflict_resp.status_code == 409
