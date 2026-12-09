"""Tests for Open3D point-cloud processing endpoints and services."""

from collections.abc import Iterator
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import numpy as np
import open3d as o3d
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.services.storage_service import atomic_write_json


def _generate_synthetic_sphere_points(
    count: int = 400,
    radius: float = 1.0,
    seed: int = 123,
) -> np.ndarray:
    """Generate deterministic points on a 3D sphere."""
    rng = np.random.default_rng(seed)
    pts = rng.normal(size=(count, 3))
    norms = np.linalg.norm(pts, axis=1, keepdims=True)
    return (pts / norms) * radius


def _write_synthetic_ply(path: Path, points: np.ndarray) -> bytes:
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(points)
    assert o3d.io.write_point_cloud(str(path), pcd, write_ascii=True)
    return path.read_bytes()


def _write_synthetic_pcd(path: Path, points: np.ndarray) -> bytes:
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(points)
    assert o3d.io.write_point_cloud(str(path), pcd, write_ascii=True)
    return path.read_bytes()


def _format_xyz_bytes(points: np.ndarray) -> bytes:
    lines = [f"{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}" for p in points]
    return ("\n".join(lines) + "\n").encode("utf-8")


@pytest.fixture()
def pcd_settings(tmp_path: Path) -> Settings:
    """Provide isolated Settings for point-cloud tests."""
    return Settings(
        storage_dir=tmp_path / "storage",
        pointcloud_workspace_dir=tmp_path / "reconstruction" / "pointcloud",
        max_pointcloud_file_size_bytes=5 * 1024 * 1024,
        upload_chunk_size_bytes=1024,
    )


@pytest.fixture()
def pcd_client(pcd_settings: Settings) -> Iterator[TestClient]:
    """Yield a TestClient with isolated temporary storage and point-cloud workspace."""
    with TestClient(create_app(settings=pcd_settings)) as client:
        yield client


def _create_project(client: TestClient, name: str = "PointCloud Test") -> str:
    resp = client.post("/api/v1/projects", json={"name": name})
    assert resp.status_code == 201
    return resp.json()["project_id"]


def test_process_ply_downsampling_outliers_normals_and_outputs(
    pcd_client: TestClient,
    pcd_settings: Settings,
    tmp_path: Path,
) -> None:
    """Verify PLY loading, voxel downsampling, statistical outlier removal, normals, and output."""
    project_id = _create_project(pcd_client)

    sphere_pts = _generate_synthetic_sphere_points(count=450, radius=1.0, seed=7)
    # Add 2 distant outlier points far outside the unit sphere
    outliers = np.array([[25.0, 25.0, 25.0], [-30.0, 18.0, -22.0]], dtype=np.float64)
    all_pts = np.vstack([sphere_pts, outliers])
    ply_bytes = _write_synthetic_ply(tmp_path / "sphere_with_outliers.ply", all_pts)

    resp = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("sphere.ply", ply_bytes, "application/octet-stream")},
        data={
            "enable_voxel_downsampling": "true",
            "voxel_size": "0.15",
            "enable_statistical_outlier_removal": "true",
            "stat_nb_neighbors": "15",
            "stat_std_ratio": "1.5",
            "enable_radius_outlier_removal": "false",
            "estimate_normals": "true",
            "normal_radius": "0.5",
            "normal_max_nn": "30",
            "orient_normals": "true",
        },
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]

    job_resp = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{job_id}")
    assert job_resp.status_code == 200
    job = job_resp.json()
    assert job["status"] == "completed"
    assert job["input_stats"]["point_count"] == 452
    assert job["downsampled_points_removed"] > 0
    assert job["removed_outliers_count"] >= 2
    assert job["normals_estimated"] is True
    assert job["normals_oriented"] is True
    assert job["output_stats"]["has_normals"] is True
    assert job["output_stats"]["point_count"] < 452

    # Bounding box of cleaned sphere should no longer include the 25.0/-30.0 outliers
    out_bbox = job["output_stats"]["bounding_box"]
    assert all(abs(v) <= 1.2 for v in out_bbox["min_bound"])
    assert all(abs(v) <= 1.2 for v in out_bbox["max_bound"])

    # Output metadata endpoint & saved PLY verification
    out_resp = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{job_id}/output")
    assert out_resp.status_code == 200
    out_meta = out_resp.json()
    assert out_meta["output_format"] == "ply"
    assert out_meta["output_filename"] == "processed.ply"
    assert str(pcd_settings.resolved_pointcloud_workspace_dir) not in json.dumps(out_meta)

    job_dir = pcd_settings.resolved_pointcloud_workspace_dir / project_id / job_id
    saved_ply = job_dir / "output" / "processed.ply"
    original_input = job_dir / "input" / "input.ply"
    assert saved_ply.is_file()
    assert original_input.is_file()
    assert original_input.read_bytes() == ply_bytes

    reloaded = o3d.io.read_point_cloud(str(saved_ply))
    assert len(reloaded.points) == out_meta["output_stats"]["point_count"]
    assert reloaded.has_normals()


def test_process_pcd_and_xyz_with_radius_outlier_removal(
    pcd_client: TestClient,
    tmp_path: Path,
) -> None:
    """Verify PCD and XYZ formats, radius outlier removal, and job listing."""
    project_id = _create_project(pcd_client)

    dense_cluster = _generate_synthetic_sphere_points(count=200, radius=0.4, seed=11)
    isolated_point = np.array([[5.0, 5.0, 5.0]], dtype=np.float64)
    pts = np.vstack([dense_cluster, isolated_point])

    pcd_bytes = _write_synthetic_pcd(tmp_path / "cluster.pcd", pts)
    pcd_resp = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("cluster.pcd", pcd_bytes, "application/octet-stream")},
        data={
            "enable_voxel_downsampling": "false",
            "enable_statistical_outlier_removal": "false",
            "enable_radius_outlier_removal": "true",
            "radius_nb_points": "5",
            "radius": "0.3",
            "estimate_normals": "true",
            "normal_radius": "0.3",
        },
    )
    assert pcd_resp.status_code == 202
    pcd_job_id = pcd_resp.json()["job_id"]
    pcd_job = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{pcd_job_id}").json()
    assert pcd_job["status"] == "completed"
    assert pcd_job["input_format"] == "pcd"
    assert pcd_job["removed_outliers_count"] == 1
    assert pcd_job["output_stats"]["point_count"] == 200

    xyz_bytes = _format_xyz_bytes(dense_cluster)
    xyz_resp = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("scan.xyz", xyz_bytes, "text/plain")},
        data={
            "enable_voxel_downsampling": "true",
            "voxel_size": "0.05",
            "enable_statistical_outlier_removal": "false",
            "estimate_normals": "false",
        },
    )
    assert xyz_resp.status_code == 202
    xyz_job_id = xyz_resp.json()["job_id"]
    xyz_job = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{xyz_job_id}").json()
    assert xyz_job["status"] == "completed"
    assert xyz_job["input_format"] == "xyz"
    assert xyz_job["normals_estimated"] is False
    assert xyz_job["output_stats"]["has_normals"] is False

    list_resp = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 2


def test_empty_point_cloud_and_invalid_inputs_rejected(
    pcd_client: TestClient,
    pcd_settings: Settings,
) -> None:
    """Verify empty files, empty PLY clouds, malformed headers, and bad extensions fail cleanly."""
    project_id = _create_project(pcd_client)

    bad_ext = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("mesh.obj", b"v 0 0 0\n", "text/plain")},
    )
    assert bad_ext.status_code == 400

    empty_file = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("empty.ply", b"", "application/octet-stream")},
    )
    assert empty_file.status_code == 400

    bad_ply = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("bad.ply", b"NOT_A_PLY_HEADER\n0 0 0\n", "application/octet-stream")},
    )
    assert bad_ply.status_code == 400

    bad_xyz = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("bad.xyz", b"abc def ghi\n", "text/plain")},
    )
    assert bad_xyz.status_code == 400

    invalid_params = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("ok.xyz", b"0.0 0.0 0.0\n", "text/plain")},
        data={"voxel_size": "-0.5"},
    )
    assert invalid_params.status_code == 422

    # Valid PLY header with 0 vertices -> job transitions to failed cleanly
    zero_vertex_ply = (
        b"ply\nformat ascii 1.0\nelement vertex 0\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
    )
    zero_resp = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("zero.ply", zero_vertex_ply, "application/octet-stream")},
    )
    assert zero_resp.status_code == 202
    zero_job_id = zero_resp.json()["job_id"]
    zero_job = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{zero_job_id}").json()
    assert zero_job["status"] == "failed"
    assert "zero" in zero_job["error_message"].lower()

    out_resp = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{zero_job_id}/output")
    assert out_resp.status_code == 422

    # Oversized upload rejected mid-stream with 413
    pcd_settings.max_pointcloud_file_size_bytes = 256
    oversized_xyz = _format_xyz_bytes(_generate_synthetic_sphere_points(count=40))
    too_big = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("huge.xyz", oversized_xyz, "text/plain")},
    )
    assert too_big.status_code == 413


def test_path_traversal_invalid_ids_and_unfinished_output_conflict(
    pcd_client: TestClient,
    pcd_settings: Settings,
) -> None:
    """Verify path traversal sanitization, invalid UUID handling, and 409 on unfinished jobs."""
    missing_id = str(uuid4())
    assert pcd_client.get(f"/api/v1/projects/{missing_id}/point-clouds").status_code == 404
    assert pcd_client.get("/api/v1/projects/not-a-uuid/point-clouds").status_code == 422

    project_id = _create_project(pcd_client)
    assert (
        pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{missing_id}").status_code
        == 404
    )
    assert (
        pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/bad-uuid").status_code == 422
    )

    # Traversal filename sanitized and written strictly inside job workspace
    xyz_bytes = _format_xyz_bytes(_generate_synthetic_sphere_points(count=50))
    resp = pcd_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": (r"..\..\evil\../cloud.xyz", xyz_bytes, "text/plain")},
        data={"enable_voxel_downsampling": "false", "enable_statistical_outlier_removal": "false"},
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    job = pcd_client.get(f"/api/v1/projects/{project_id}/point-clouds/{job_id}").json()
    assert job["original_filename"] == "cloud.xyz"
    expected_out = (
        pcd_settings.resolved_pointcloud_workspace_dir
        / project_id
        / job_id
        / "output"
        / "processed.ply"
    )
    assert expected_out.is_file()
    assert expected_out.resolve().is_relative_to(
        pcd_settings.resolved_pointcloud_workspace_dir.resolve()
    )

    # Unfinished job returns 409 Conflict on /output
    pending_job_id = str(uuid4())
    meta_file = (
        pcd_settings.resolved_storage_dir
        / "projects"
        / project_id
        / "metadata"
        / "pointclouds.json"
    )
    existing = json.loads(meta_file.read_text(encoding="utf-8"))
    existing.append(
        {
            "job_id": pending_job_id,
            "project_id": project_id,
            "status": "processing",
            "stage": "processing",
            "original_filename": "pending.ply",
            "input_format": "ply",
            "input_file_size": 100,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "started_at": datetime.now(timezone.utc).isoformat(),
            "completed_at": None,
            "parameters": {},
            "input_stats": None,
            "output_stats": None,
            "removed_outliers_count": 0,
            "downsampled_points_removed": 0,
            "normals_estimated": False,
            "normals_oriented": False,
            "output_file_size": None,
            "workspace_relative_path": f"{project_id}/{pending_job_id}",
            "output_relative_path": None,
            "error_message": None,
        }
    )
    atomic_write_json(meta_file, existing)
    assert (
        pcd_client.get(
            f"/api/v1/projects/{project_id}/point-clouds/{pending_job_id}/output"
        ).status_code
        == 409
    )
