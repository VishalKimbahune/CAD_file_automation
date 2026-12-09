"""Tests for general-purpose mesh reconstruction, optimization, quality, and CAD strategy routing."""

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


def _make_sphere_ply_bytes(path: Path, radius: float = 1.0) -> bytes:
    """Create a dense uniform curved sphere point cloud with outward normals."""
    mesh = o3d.geometry.TriangleMesh.create_sphere(radius=radius, resolution=20)
    pcd = mesh.sample_points_uniformly(number_of_points=1200)
    pcd.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=0.35, max_nn=30))
    pcd.orient_normals_consistent_tangent_plane(12)
    assert o3d.io.write_point_cloud(str(path), pcd, write_ascii=True)
    return path.read_bytes()


def _make_mechanical_box_with_hole_ply_bytes(path: Path) -> tuple[bytes, list[float]]:
    """Create a synthetic sharp-edged mechanical block with a through-hole."""
    box = o3d.geometry.TriangleMesh.create_box(width=2.0, height=1.2, depth=0.6)
    box.compute_triangle_normals()
    # Sample points densely on the box faces and carve out a cylindrical through-hole along Z
    pcd = box.sample_points_poisson_disk(number_of_points=2500, use_triangle_normal=True)
    pts = np.asarray(pcd.points)
    hole_mask = ((pts[:, 0] - 1.0) ** 2 + (pts[:, 1] - 0.6) ** 2) >= (0.25**2)
    filtered_pts = pts[hole_mask]
    filtered_normals = np.asarray(pcd.normals)[hole_mask]

    mech_pcd = o3d.geometry.PointCloud()
    mech_pcd.points = o3d.utility.Vector3dVector(filtered_pts)
    mech_pcd.normals = o3d.utility.Vector3dVector(filtered_normals)
    assert o3d.io.write_point_cloud(str(path), mech_pcd, write_ascii=True)
    extent = [float(v) for v in mech_pcd.get_axis_aligned_bounding_box().get_extent()]
    return path.read_bytes(), extent


def _make_incomplete_noisy_hemisphere_xyz_bytes(seed: int = 99) -> bytes:
    """Create an incomplete, noisy open hemisphere (missing lower half + noise)."""
    rng = np.random.default_rng(seed)
    phi = np.linspace(0.05, np.pi * 0.48, 16)
    theta = np.linspace(0.0, 2.0 * np.pi, 32, endpoint=False)
    pp, tt = np.meshgrid(phi, theta)
    pts = np.column_stack(
        [np.sin(pp) * np.cos(tt), np.sin(pp) * np.sin(tt), np.cos(pp)]
    ).reshape(-1, 3)
    pts += rng.normal(scale=0.06, size=pts.shape)
    lines = [f"{p[0]:.6f} {p[1]:.6f} {p[2]:.6f}" for p in pts]
    return ("\n".join(lines) + "\n").encode("utf-8")


@pytest.fixture()
def mesh_settings(tmp_path: Path) -> Settings:
    """Provide isolated Settings for Step 8 mesh reconstruction tests."""
    return Settings(
        storage_dir=tmp_path / "storage",
        pointcloud_workspace_dir=tmp_path / "reconstruction" / "pointcloud",
        mesh_workspace_dir=tmp_path / "reconstruction" / "mesh",
        max_pointcloud_file_size_bytes=10 * 1024 * 1024,
        max_mesh_input_pointcloud_size_bytes=10 * 1024 * 1024,
        upload_chunk_size_bytes=1024,
    )


@pytest.fixture()
def mesh_client(mesh_settings: Settings) -> Iterator[TestClient]:
    """Yield a TestClient with isolated temporary storage and mesh workspace."""
    with TestClient(create_app(settings=mesh_settings)) as client:
        yield client


def _create_project(client: TestClient, name: str = "Mesh Test") -> str:
    resp = client.post("/api/v1/projects", json={"name": name})
    assert resp.status_code == 201
    return resp.json()["project_id"]


def test_mesh_algorithms_endpoint_and_curved_poisson_reconstruction(
    mesh_client: TestClient,
    mesh_settings: Settings,
    tmp_path: Path,
) -> None:
    """Verify verified mesh algorithm listing and Poisson reconstruction of curved geometry."""
    algos_resp = mesh_client.get("/api/v1/system/mesh-algorithms")
    assert algos_resp.status_code == 200
    algos = {item["algorithm"]: item for item in algos_resp.json()}
    assert set(algos.keys()) == {"poisson", "ball_pivoting", "alpha_shape"}

    project_id = _create_project(mesh_client, name="Curved Sphere")
    sphere_bytes = _make_sphere_ply_bytes(tmp_path / "sphere.ply", radius=1.5)

    resp = mesh_client.post(
        f"/api/v1/projects/{project_id}/meshes",
        files={"file": ("sphere.ply", sphere_bytes, "application/octet-stream")},
        data={
            "algorithm": "poisson",
            "poisson_depth": "6",
            "enable_poisson_trim": "false",
            "preserve_sharp_features": "true",
            "taubin_smooth_iterations": "0",
            "export_preview_glb": "true",
        },
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]

    job = mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{job_id}").json()
    assert job["status"] == "completed"
    assert job["algorithm"] == "poisson"

    quality = job["quality_report"]
    assert quality["triangle_count"] > 100
    assert quality["is_watertight"] is True
    assert quality["is_edge_manifold"] is True
    assert quality["volume"] is not None
    assert quality["volume"] > 10.0
    assert quality["deviation_from_input"]["measured_point_count"] == 1200
    assert quality["deviation_from_input"]["rms_distance"] < 0.05

    # Dimensional accuracy preserved (radius 1.5 -> extent ~3.0 in each axis)
    for axis_extent in quality["bounding_box"]["extent"]:
        assert 2.8 <= axis_extent <= 3.2

    # Provenance distinguishes measured input vs reconstructed surface
    prov = job["geometry_provenance"]
    assert prov["measured_source"] == "uploaded_point_cloud:sphere.ply"
    assert prov["reconstructed_surface"] == "poisson"
    assert prov["extrapolated_gap_filling"] is True
    assert prov["scale_modified"] is False
    assert prov["smoothing_applied"] is False

    profile = job["geometry_profile"]
    assert profile["recommended_cad_strategy"] in {"freeform_nurbs", "hybrid_parametric_freeform"}
    assert profile["confidence_score"] >= 0.7

    out_resp = mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{job_id}/output")
    assert out_resp.status_code == 200
    out_meta = out_resp.json()
    assert out_meta["raw_mesh_file_size"] > 0
    assert out_meta["optimized_mesh_file_size"] > 0
    assert out_meta["preview_glb_file_size"] > 0
    assert str(mesh_settings.resolved_mesh_workspace_dir) not in json.dumps(out_meta)

    job_dir = mesh_settings.resolved_mesh_workspace_dir / project_id / job_id
    assert (job_dir / "output" / "raw_mesh.ply").is_file()
    assert (job_dir / "output" / "optimized_mesh.ply").is_file()
    assert (job_dir / "output" / "preview.glb").is_file()


def test_mechanical_sharp_edges_and_hole_preserved_with_ball_pivoting(
    mesh_client: TestClient,
    tmp_path: Path,
) -> None:
    """Verify Ball Pivoting preserves sharp edges, hole boundaries, and exact dimensions."""
    project_id = _create_project(mesh_client, name="Mechanical Block")
    mech_bytes, expected_extent = _make_mechanical_box_with_hole_ply_bytes(tmp_path / "mech.ply")

    resp = mesh_client.post(
        f"/api/v1/projects/{project_id}/meshes",
        files={"file": ("bracket.ply", mech_bytes, "application/octet-stream")},
        data={
            "algorithm": "ball_pivoting",
            "preserve_sharp_features": "true",
            "taubin_smooth_iterations": "0",
            "export_preview_glb": "false",
        },
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]

    job = mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{job_id}").json()
    assert job["status"] == "completed"
    assert job["algorithm"] == "ball_pivoting"
    assert job["algorithm_parameters_used"]["radii_auto_computed"] is True
    assert job["preview_glb_relative_path"] is None

    quality = job["quality_report"]
    # Open through-hole means mesh is NOT falsely claimed watertight
    assert quality["is_watertight"] is False
    assert quality["volume"] is None
    assert quality["boundary_loop_count"] >= 1

    # Verify dimensional bounding box matches original 2.0 x 1.2 x 0.6 block
    for got, exp in zip(quality["bounding_box"]["extent"], expected_extent, strict=True):
        assert abs(got - exp) < 0.05

    profile = job["geometry_profile"]
    assert profile["sharp_edge_ratio"] > 0.02
    assert profile["planar_or_orthogonal_ratio"] > 0.5
    assert profile["recommended_cad_strategy"] == "parametric_primitives"
    assert job["geometry_provenance"]["extrapolated_gap_filling"] is False
    assert job["geometry_provenance"]["hole_filling_applied"] is False


def test_chaining_from_step7_pointcloud_job_with_alpha_shape(
    mesh_client: TestClient,
    tmp_path: Path,
) -> None:
    """Verify Step 8 consumes completed Step 7 point-cloud output via source_pointcloud_job_id."""
    project_id = _create_project(mesh_client, name="Chained Pipeline")
    sphere_bytes = _make_sphere_ply_bytes(tmp_path / "chain_sphere.ply", radius=0.8)

    pcd_resp = mesh_client.post(
        f"/api/v1/projects/{project_id}/point-clouds",
        files={"file": ("cloud.ply", sphere_bytes, "application/octet-stream")},
        data={
            "enable_voxel_downsampling": "false",
            "enable_statistical_outlier_removal": "false",
            "estimate_normals": "true",
        },
    )
    assert pcd_resp.status_code == 202
    pcd_job_id = pcd_resp.json()["job_id"]

    mesh_resp = mesh_client.post(
        f"/api/v1/projects/{project_id}/meshes",
        data={
            "source_pointcloud_job_id": pcd_job_id,
            "algorithm": "alpha_shape",
            "alpha": "0.6",
        },
    )
    assert mesh_resp.status_code == 202
    mesh_job_id = mesh_resp.json()["job_id"]

    job = mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{mesh_job_id}").json()
    assert job["status"] == "completed"
    assert job["source_pointcloud_job_id"] == pcd_job_id
    assert job["geometry_provenance"]["measured_source"] == f"pointcloud_job:{pcd_job_id}"
    assert job["quality_report"]["triangle_count"] > 0

    list_resp = mesh_client.get(f"/api/v1/projects/{project_id}/meshes")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1


def test_incomplete_noisy_cloud_honest_quality_and_warnings(
    mesh_client: TestClient,
) -> None:
    """Verify noisy incomplete hemisphere reports open boundaries, warnings, and no fake watertightness."""
    project_id = _create_project(mesh_client, name="Incomplete Noisy Scan")
    noisy_xyz = _make_incomplete_noisy_hemisphere_xyz_bytes()

    resp = mesh_client.post(
        f"/api/v1/projects/{project_id}/meshes",
        files={"file": ("partial.xyz", noisy_xyz, "text/plain")},
        data={
            "algorithm": "ball_pivoting",
            "ball_pivoting_radii": "0.18,0.35",
        },
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]

    job = mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{job_id}").json()
    assert job["status"] == "completed"
    quality = job["quality_report"]
    assert quality["is_watertight"] is False
    assert quality["volume"] is None
    assert quality["boundary_loop_count"] >= 1
    assert len(job["geometry_profile"]["warnings"]) >= 1
    assert job["geometry_profile"]["confidence_score"] < 1.0


def test_invalid_inputs_path_traversal_and_failure_states(
    mesh_client: TestClient,
    mesh_settings: Settings,
    tmp_path: Path,
) -> None:
    """Verify validation errors, degenerate failure handling, path safety, and 409/422 responses."""
    missing_id = str(uuid4())
    assert mesh_client.get(f"/api/v1/projects/{missing_id}/meshes").status_code == 404
    assert mesh_client.get("/api/v1/projects/bad-uuid/meshes").status_code == 422

    project_id = _create_project(mesh_client)

    # Neither source_pointcloud_job_id nor file provided -> 400
    assert mesh_client.post(f"/api/v1/projects/{project_id}/meshes").status_code == 400

    # Both provided -> 400
    sphere_bytes = _make_sphere_ply_bytes(tmp_path / "both.ply", radius=0.5)
    both_resp = mesh_client.post(
        f"/api/v1/projects/{project_id}/meshes",
        files={"file": ("both.ply", sphere_bytes, "application/octet-stream")},
        data={"source_pointcloud_job_id": missing_id},
    )
    assert both_resp.status_code == 400

    # Invalid radii -> 422
    bad_radii = mesh_client.post(
        f"/api/v1/projects/{project_id}/meshes",
        files={"file": ("both.ply", sphere_bytes, "application/octet-stream")},
        data={"algorithm": "ball_pivoting", "ball_pivoting_radii": "-0.1,0.5"},
    )
    assert bad_radii.status_code == 422

    # Degenerate cloud with too few points -> job transitions to failed cleanly
    tiny_xyz = b"0.0 0.0 0.0\n1.0 0.0 0.0\n0.0 1.0 0.0\n"
    fail_resp = mesh_client.post(
        f"/api/v1/projects/{project_id}/meshes",
        files={"file": (r"..\..\evil\tiny.xyz", tiny_xyz, "text/plain")},
        data={"algorithm": "alpha_shape", "alpha": "0.1"},
    )
    assert fail_resp.status_code == 202
    fail_job_id = fail_resp.json()["job_id"]
    fail_job = mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{fail_job_id}").json()
    assert fail_job["status"] == "failed"
    assert fail_job["source_filename"] == "tiny.xyz"
    assert (
        mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{fail_job_id}/output").status_code
        == 422
    )

    # Unfinished job -> 409 Conflict
    pending_id = str(uuid4())
    meta_file = (
        mesh_settings.resolved_storage_dir / "projects" / project_id / "metadata" / "meshes.json"
    )
    records = json.loads(meta_file.read_text(encoding="utf-8"))
    records.append(
        {
            "job_id": pending_id,
            "project_id": project_id,
            "status": "processing",
            "stage": "processing",
            "algorithm": "poisson",
            "source_pointcloud_job_id": None,
            "source_filename": "pending.ply",
            "source_format": "ply",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "parameters": {},
            "workspace_relative_path": f"{project_id}/{pending_id}",
        }
    )
    atomic_write_json(meta_file, records)
    assert (
        mesh_client.get(f"/api/v1/projects/{project_id}/meshes/{pending_id}/output").status_code
        == 409
    )
