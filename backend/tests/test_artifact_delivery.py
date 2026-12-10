"""Tests for secure 3D artifact and original media delivery endpoints."""

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
import struct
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
    get_colmap_job_paths,
)


@pytest.fixture()
def art_settings(tmp_path: Path) -> Settings:
    """Isolated workspace configuration for artifact delivery tests."""
    return Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "reconstruction" / "colmap",
        pointcloud_workspace_dir=tmp_path / "reconstruction" / "pointcloud",
        mesh_workspace_dir=tmp_path / "reconstruction" / "mesh",
        geometry_workspace_dir=tmp_path / "geometry",
    )


@pytest.fixture()
def art_client(art_settings: Settings) -> Iterator[TestClient]:
    """Yield FastAPI TestClient wired to isolated artifact storage."""
    with TestClient(create_app(settings=art_settings)) as client:
        yield client


def test_upload_image_file_delivery_preserves_original_bytes(art_client: TestClient) -> None:
    """Verify original uploaded images are served inline and unmodified."""
    proj = art_client.post("/api/v1/projects", json={"name": "Photo Gallery Test"})
    assert proj.status_code == 201
    pid = proj.json()["project_id"]

    # Minimal valid PNG bytes
    import cv2

    img = np.full((32, 32, 3), (30, 140, 220), dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", img)
    assert ok
    original_bytes = encoded.tobytes()

    up = art_client.post(
        f"/api/v1/projects/{pid}/uploads",
        files=[("files", ("part_front.png", original_bytes, "image/png"))],
    )
    assert up.status_code == 201
    file_id = up.json()["files"][0]["file_id"]

    resp = art_client.get(f"/api/v1/projects/{pid}/uploads/{file_id}/file")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/png")
    assert "inline" in resp.headers.get("content-disposition", "")
    assert resp.content == original_bytes

    dl_resp = art_client.get(f"/api/v1/projects/{pid}/uploads/{file_id}/file?download=true")
    assert dl_resp.status_code == 200
    assert "attachment" in dl_resp.headers.get("content-disposition", "")

    # Missing file / cross-project isolation
    other = art_client.post("/api/v1/projects", json={"name": "Other Project"})
    other_id = other.json()["project_id"]
    assert art_client.get(f"/api/v1/projects/{other_id}/uploads/{file_id}/file").status_code == 404
    assert art_client.get(f"/api/v1/projects/{pid}/uploads/{uuid4()}/file").status_code == 404


def test_colmap_sparse_ply_and_inputs_delivery(
    art_client: TestClient,
    art_settings: Settings,
) -> None:
    """Verify COLMAP binary points3D exports as a valid RGB PLY and maps input photos."""
    proj = art_client.post("/api/v1/projects", json={"name": "Sparse PLY Test"})
    pid = proj.json()["project_id"]

    import cv2

    img = np.full((24, 24, 3), (120, 120, 120), dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", img)
    assert ok
    up = art_client.post(
        f"/api/v1/projects/{pid}/uploads",
        files=[
            ("files", ("view1.jpg", encoded.tobytes(), "image/jpeg")),
            ("files", ("view2.jpg", encoded.tobytes(), "image/jpeg")),
        ],
    )
    assert up.status_code == 201
    uploaded_ids = [item["file_id"] for item in up.json()["files"]]

    job_id = str(uuid4())
    job_paths = get_colmap_job_paths(art_settings, UUID(pid), UUID(job_id))
    ensure_colmap_job_directories(job_paths)
    model_dir = job_paths.sparse / "0"
    model_dir.mkdir(parents=True, exist_ok=True)

    # cameras.bin: 1 camera minimal header
    (model_dir / "cameras.bin").write_bytes(struct.pack("<Q", 1) + b"\x00" * 32)
    # images.bin: 2 registered images named img_0001.jpg and img_0002.jpg
    img_bin = bytearray(struct.pack("<Q", 2))
    for idx, name in enumerate((b"img_0001.jpg\x00", b"img_0002.jpg\x00"), start=1):
        img_bin.extend(struct.pack("<I7dI", idx, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1))
        img_bin.extend(name)
        img_bin.extend(struct.pack("<Q", 0))
    (model_dir / "images.bin").write_bytes(bytes(img_bin))

    # points3D.bin: 3 colored 3D points
    pts_bin = bytearray(struct.pack("<Q", 3))
    expected = [
        (1, 0.0, 0.0, 0.0, 255, 0, 0),
        (2, 1.0, 2.0, 3.0, 0, 255, 0),
        (3, -1.5, 0.5, 2.5, 0, 0, 255),
    ]
    for point_id, x, y, z, r, g, b in expected:
        pts_bin.extend(struct.pack("<QdddBBBdQ", point_id, x, y, z, r, g, b, 0.1, 0))
    (model_dir / "points3D.bin").write_bytes(bytes(pts_bin))

    recon_meta = (
        art_settings.resolved_storage_dir / "projects" / pid / "metadata" / "reconstructions.json"
    )
    atomic_write_json(
        recon_meta,
        [
            {
                "job_id": job_id,
                "project_id": pid,
                "engine": "colmap",
                "engine_kind": "traditional_sfm",
                "status": "completed",
                "stage": "completed",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "input_image_count": 2,
                "extracted_video_frame_count": 0,
                "prepared_image_count": 2,
                "workspace_relative_path": job_paths.workspace_relative_path,
                "sparse_output_relative_path": job_paths.sparse_relative_path,
                "error_message": None,
            }
        ],
    )

    ply_resp = art_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}/sparse-ply")
    assert ply_resp.status_code == 200
    assert ply_resp.content.startswith(b"ply\n")

    tmp_ply = art_settings.resolved_storage_dir / "verify_sparse.ply"
    tmp_ply.write_bytes(ply_resp.content)
    loaded = o3d.io.read_point_cloud(str(tmp_ply))
    assert len(loaded.points) == 3
    assert loaded.has_colors()

    inputs_resp = art_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}/inputs")
    assert inputs_resp.status_code == 200
    assert inputs_resp.json()["input_file_ids"] == uploaded_ids
    assert inputs_resp.json()["registered_file_ids"] == uploaded_ids


def test_pointcloud_and_mesh_artifact_file_delivery(
    art_client: TestClient,
    art_settings: Settings,
) -> None:
    """Verify completed Step 7 PLY and Step 8 PLY/GLB/STL delivery endpoints."""
    proj = art_client.post("/api/v1/projects", json={"name": "Mesh & PCD Artifacts"})
    pid = proj.json()["project_id"]

    # Create synthetic point cloud PLY with normals
    box = trimesh.creation.box(extents=[1.0, 1.0, 1.0])
    pts, _ = trimesh.sample.sample_surface(box, 1200)
    pcd = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(pts))
    pcd_file = art_settings.resolved_storage_dir / "input_box.ply"
    pcd_file.parent.mkdir(parents=True, exist_ok=True)
    assert o3d.io.write_point_cloud(str(pcd_file), pcd)

    pcd_resp = art_client.post(
        f"/api/v1/projects/{pid}/point-clouds",
        files={"file": ("input_box.ply", pcd_file.read_bytes(), "application/octet-stream")},
        data={"enable_voxel_downsampling": "false", "enable_statistical_outlier_removal": "false"},
    )
    assert pcd_resp.status_code == 202
    pcd_job_id = pcd_resp.json()["job_id"]

    pcd_file_resp = art_client.get(f"/api/v1/projects/{pid}/point-clouds/{pcd_job_id}/file")
    assert pcd_file_resp.status_code == 200
    assert pcd_file_resp.content.startswith(b"ply\n")

    # Chain Step 8 Alpha Shape mesh reconstruction from Step 7 point cloud
    mesh_resp = art_client.post(
        f"/api/v1/projects/{pid}/meshes",
        data={
            "source_pointcloud_job_id": pcd_job_id,
            "algorithm": "alpha_shape",
            "alpha": "0.6",
            "export_preview_glb": "true",
        },
    )
    assert mesh_resp.status_code == 202
    mesh_job_id = mesh_resp.json()["job_id"]

    opt_resp = art_client.get(f"/api/v1/projects/{pid}/meshes/{mesh_job_id}/file?variant=optimized")
    assert opt_resp.status_code == 200
    assert opt_resp.content.startswith(b"ply\n")

    raw_resp = art_client.get(f"/api/v1/projects/{pid}/meshes/{mesh_job_id}/file?variant=raw")
    assert raw_resp.status_code == 200
    assert raw_resp.content.startswith(b"ply\n")

    glb_resp = art_client.get(f"/api/v1/projects/{pid}/meshes/{mesh_job_id}/file?variant=glb")
    assert glb_resp.status_code == 200
    assert glb_resp.content[:4] == b"glTF"

    # Optional STL not created by default -> honest 404
    stl_resp = art_client.get(f"/api/v1/projects/{pid}/meshes/{mesh_job_id}/file?variant=stl")
    assert stl_resp.status_code == 404


def test_colmap_prepared_images_and_logs_delivery(
    art_client: TestClient,
    art_settings: Settings,
) -> None:
    """Verify read-only prepared-images listing/serving and bounded stage log delivery."""
    proj = art_client.post("/api/v1/projects", json={"name": "Prep Images & Logs"})
    pid = proj.json()["project_id"]
    job_id = uuid4()
    job_paths = get_colmap_job_paths(art_settings, UUID(pid), job_id)
    ensure_colmap_job_directories(job_paths)

    (job_paths.images / "img_0001.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpeg")
    (job_paths.images / "vid_0001_frame_0001.jpg").write_bytes(b"\xff\xd8\xff\xe0frame1")
    (job_paths.logs / "feature_extraction.log").write_text("line1\nline2\n", encoding="utf-8")

    proj_dir = art_settings.resolved_storage_dir / "projects" / pid / "metadata"
    atomic_write_json(
        proj_dir / "reconstructions.json",
        [
            {
                "job_id": str(job_id),
                "project_id": pid,
                "engine": "colmap",
                "engine_kind": "traditional_sfm",
                "status": "completed",
                "stage": "completed",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "input_image_count": 1,
                "extracted_video_frame_count": 1,
                "prepared_image_count": 2,
                "workspace_relative_path": job_paths.workspace_relative_path,
                "sparse_output_relative_path": job_paths.sparse_relative_path,
                "error_message": None,
            }
        ],
    )

    prep_list = art_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}/prepared-images")
    assert prep_list.status_code == 200
    assert prep_list.json()["count"] == 2
    names = [item["filename"] for item in prep_list.json()["images"]]
    assert names == ["img_0001.jpg", "vid_0001_frame_0001.jpg"]

    img_resp = art_client.get(
        f"/api/v1/projects/{pid}/reconstructions/{job_id}/prepared-images/img_0001.jpg"
    )
    assert img_resp.status_code == 200
    assert img_resp.content == b"\xff\xd8\xff\xe0testjpeg"

    bad_resp = art_client.get(
        f"/api/v1/projects/{pid}/reconstructions/{job_id}/prepared-images/..secret.jpg"
    )
    assert bad_resp.status_code == 400

    logs_resp = art_client.get(f"/api/v1/projects/{pid}/reconstructions/{job_id}/logs")
    assert logs_resp.status_code == 200
    assert logs_resp.json()["stages"][0]["stage"] == "feature_extraction"
    assert "line2" in logs_resp.json()["stages"][0]["tail"]
