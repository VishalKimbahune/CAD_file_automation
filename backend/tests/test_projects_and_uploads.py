"""Tests for project management and image/video upload endpoints."""

from collections.abc import Iterator
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app

JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
WEBP_BYTES = b"RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x00\x00\x00\x00\x00\x00\x00"
MP4_BYTES = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41"
MOV_BYTES = b"\x00\x00\x00\x14ftypqt  \x20\x05\x03\x00qt  "
AVI_BYTES = b"RIFF\x20\x00\x00\x00AVI LIST\x00\x00\x00\x00"


@pytest.fixture()
def storage_root(tmp_path: Path) -> Path:
    """Provide an isolated temporary storage directory per test."""
    return tmp_path / "storage"


@pytest.fixture()
def upload_client(storage_root: Path) -> Iterator[TestClient]:
    """Yield a TestClient configured with isolated temporary storage."""
    settings = Settings(
        storage_dir=storage_root,
        max_upload_file_size_bytes=1024 * 1024,
        max_upload_files_per_request=5,
        upload_chunk_size_bytes=1024,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        yield client


def _create_project(client: TestClient, name: str | None = "Test Object") -> dict:
    payload = {"name": name, "description": "Sample CAD scan"} if name else None
    response = client.post("/api/v1/projects", json=payload)
    assert response.status_code == 201
    return response.json()


def test_project_create_list_and_retrieve(
    upload_client: TestClient,
    storage_root: Path,
) -> None:
    """Verify project creation, listing, retrieval, and directory layout."""
    created_default = upload_client.post("/api/v1/projects")
    assert created_default.status_code == 201
    default_data = created_default.json()
    assert default_data["name"].startswith("project-")
    assert default_data["image_count"] == 0
    assert default_data["video_count"] == 0
    assert default_data["total_files"] == 0

    created_named = _create_project(upload_client, name="Bracket Scan")
    project_id = created_named["project_id"]

    project_dir = storage_root / "projects" / project_id
    assert (project_dir / "uploads" / "images").is_dir()
    assert (project_dir / "uploads" / "videos").is_dir()
    assert (project_dir / "metadata" / "project.json").is_file()
    assert (project_dir / "metadata" / "uploads.json").is_file()

    list_response = upload_client.get("/api/v1/projects")
    assert list_response.status_code == 200
    list_data = list_response.json()
    assert list_data["total"] == 2
    assert {p["project_id"] for p in list_data["projects"]} == {
        default_data["project_id"],
        project_id,
    }

    get_response = upload_client.get(f"/api/v1/projects/{project_id}")
    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Bracket Scan"


def test_multiple_image_uploads_and_metadata(
    upload_client: TestClient,
    storage_root: Path,
) -> None:
    """Verify multiple image formats upload together and produce accurate metadata."""
    project = _create_project(upload_client)
    project_id = project["project_id"]

    response = upload_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[
            ("files", ("front.jpg", JPEG_BYTES, "image/jpeg")),
            ("files", ("side.png", PNG_BYTES, "image/png")),
            ("files", ("top.webp", WEBP_BYTES, "image/webp")),
        ],
    )
    assert response.status_code == 201
    data = response.json()
    assert data["project_id"] == project_id
    assert data["uploaded_count"] == 3
    assert len(data["files"]) == 3

    images_dir = storage_root / "projects" / project_id / "uploads" / "images"
    for item in data["files"]:
        assert item["media_type"] == "image"
        assert item["project_id"] == project_id
        assert item["file_size"] > 0
        assert (images_dir / item["stored_filename"]).is_file()
        assert str(storage_root) not in json.dumps(item)

    meta_file = storage_root / "projects" / project_id / "metadata" / "uploads.json"
    saved_records = json.loads(meta_file.read_text(encoding="utf-8"))
    assert len(saved_records) == 3

    project_detail = upload_client.get(f"/api/v1/projects/{project_id}").json()
    assert project_detail["image_count"] == 3
    assert project_detail["video_count"] == 0
    assert project_detail["total_files"] == 3


def test_video_and_mixed_uploads(
    upload_client: TestClient,
    storage_root: Path,
) -> None:
    """Verify MP4/MOV/AVI videos and mixed image+video batches store properly."""
    project = _create_project(upload_client)
    project_id = project["project_id"]

    response = upload_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[
            ("files", ("turntable.mp4", MP4_BYTES, "video/mp4")),
            ("files", ("orbit.mov", MOV_BYTES, "video/quicktime")),
            ("files", ("clip.avi", AVI_BYTES, "video/x-msvideo")),
            ("files", ("detail.jpeg", JPEG_BYTES, "image/jpeg")),
        ],
    )
    assert response.status_code == 201
    data = response.json()
    assert data["uploaded_count"] == 4

    videos_dir = storage_root / "projects" / project_id / "uploads" / "videos"
    images_dir = storage_root / "projects" / project_id / "uploads" / "images"
    assert len(list(videos_dir.iterdir())) == 3
    assert len(list(images_dir.iterdir())) == 1

    listed = upload_client.get(f"/api/v1/projects/{project_id}/uploads")
    assert listed.status_code == 200
    assert listed.json()["total"] == 4


def test_reject_unsupported_extension_mime_and_signature_mismatch(
    upload_client: TestClient,
    storage_root: Path,
) -> None:
    """Verify unsupported extensions, MIME mismatches, and bad signatures are rejected."""
    project_id = _create_project(upload_client)["project_id"]

    bad_ext = upload_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[("files", ("notes.txt", b"plain text", "text/plain"))],
    )
    assert bad_ext.status_code == 400

    bad_mime = upload_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[("files", ("photo.jpg", JPEG_BYTES, "text/plain"))],
    )
    assert bad_mime.status_code == 400

    bad_signature = upload_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[("files", ("spoofed.jpg", PNG_BYTES, "image/jpeg"))],
    )
    assert bad_signature.status_code == 400

    images_dir = storage_root / "projects" / project_id / "uploads" / "images"
    assert list(images_dir.iterdir()) == []
    assert upload_client.get(f"/api/v1/projects/{project_id}/uploads").json()["total"] == 0


def test_reject_empty_file(upload_client: TestClient) -> None:
    """Verify zero-byte files are rejected cleanly."""
    project_id = _create_project(upload_client)["project_id"]

    response = upload_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[("files", ("empty.png", b"", "image/png"))],
    )
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_file_size_limit_and_temp_cleanup(tmp_path: Path) -> None:
    """Verify streaming file size enforcement rejects oversized files and cleans temp files."""
    storage_root = tmp_path / "storage"
    settings = Settings(
        storage_dir=storage_root,
        max_upload_file_size_bytes=2048,
        max_upload_files_per_request=5,
        upload_chunk_size_bytes=1024,
    )
    with TestClient(create_app(settings=settings)) as client:
        project_id = _create_project(client)["project_id"]
        oversized_jpg = JPEG_BYTES + (b"\x00" * 3000)

        response = client.post(
            f"/api/v1/projects/{project_id}/uploads",
            files=[("files", ("large.jpg", oversized_jpg, "image/jpeg"))],
        )
        assert response.status_code == 413

        images_dir = storage_root / "projects" / project_id / "uploads" / "images"
        assert list(images_dir.iterdir()) == []
        assert client.get(f"/api/v1/projects/{project_id}/uploads").json()["total"] == 0


def test_max_files_per_request_limit(upload_client: TestClient) -> None:
    """Verify requests exceeding max_upload_files_per_request are rejected."""
    project_id = _create_project(upload_client)["project_id"]
    too_many = [("files", (f"img_{i}.jpg", JPEG_BYTES, "image/jpeg")) for i in range(6)]

    response = upload_client.post(f"/api/v1/projects/{project_id}/uploads", files=too_many)
    assert response.status_code == 400
    assert "maximum allowed" in response.json()["detail"].lower()


def test_delete_upload_and_project_isolation(
    upload_client: TestClient,
    storage_root: Path,
) -> None:
    """Verify file deletion removes file and metadata and respects project isolation."""
    project_a = _create_project(upload_client, name="Project A")["project_id"]
    project_b = _create_project(upload_client, name="Project B")["project_id"]

    upload_resp = upload_client.post(
        f"/api/v1/projects/{project_a}/uploads",
        files=[("files", ("part.png", PNG_BYTES, "image/png"))],
    )
    assert upload_resp.status_code == 201
    uploaded_file = upload_resp.json()["files"][0]
    file_id = uploaded_file["file_id"]
    stored_path = storage_root / "projects" / project_a / "uploads" / "images" / uploaded_file["stored_filename"]
    assert stored_path.is_file()

    wrong_project_del = upload_client.delete(f"/api/v1/projects/{project_b}/uploads/{file_id}")
    assert wrong_project_del.status_code == 404
    assert stored_path.is_file()

    delete_resp = upload_client.delete(f"/api/v1/projects/{project_a}/uploads/{file_id}")
    assert delete_resp.status_code == 200
    assert delete_resp.json()["deleted"] is True
    assert not stored_path.exists()
    assert upload_client.get(f"/api/v1/projects/{project_a}/uploads").json()["total"] == 0

    second_del = upload_client.delete(f"/api/v1/projects/{project_a}/uploads/{file_id}")
    assert second_del.status_code == 404


def test_invalid_project_ids_and_path_traversal_protection(
    upload_client: TestClient,
    storage_root: Path,
) -> None:
    """Verify invalid UUIDs, missing projects, and path traversal filenames are safely handled."""
    missing_uuid = str(uuid4())
    assert upload_client.get(f"/api/v1/projects/{missing_uuid}").status_code == 404
    assert upload_client.get(f"/api/v1/projects/{missing_uuid}/uploads").status_code == 404

    invalid_id = upload_client.get("/api/v1/projects/not-a-uuid")
    assert invalid_id.status_code == 422

    traversal_id = upload_client.get("/api/v1/projects/..%2F..%2Fetc")
    assert traversal_id.status_code in {404, 422}

    project_id = _create_project(upload_client)["project_id"]
    unsafe_name_resp = upload_client.post(
        f"/api/v1/projects/{project_id}/uploads",
        files=[("files", (r"..\..\evil\../payload.jpg", JPEG_BYTES, "image/jpeg"))],
    )
    assert unsafe_name_resp.status_code == 201
    uploaded = unsafe_name_resp.json()["files"][0]
    assert uploaded["original_filename"] == "payload.jpg"
    assert ".." not in uploaded["stored_filename"]
    assert "/" not in uploaded["stored_filename"]
    assert "\\" not in uploaded["stored_filename"]

    images_dir = storage_root / "projects" / project_id / "uploads" / "images"
    stored_file = images_dir / uploaded["stored_filename"]
    assert stored_file.is_file()
    assert stored_file.resolve().is_relative_to(images_dir.resolve())
