"""Tests for Option 1 hybrid reconstruction engine interfaces and policies."""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.services.engines import (
    Pi3ReconstructionEngine,
    VggtReconstructionEngine,
)
from backend.app.services.segmentation_service import Sam2SegmentationAdapter
from backend.app.services.storage_service import get_colmap_job_paths


def test_hybrid_engines_status_defaults_and_vram_policy(tmp_path: Path) -> None:
    """Verify COLMAP is default/primary and optional AI engines + SAM 2 are disabled."""
    settings = Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "colmap",
    )
    with TestClient(create_app(settings=settings)) as client:
        resp = client.get("/api/v1/system/engines")
        assert resp.status_code == 200
        data = resp.json()

        assert data["default_engine"] == "colmap"
        assert data["gpu_vram_budget_gb"] == 6.0
        assert data["allow_concurrent_gpu_models"] is False
        assert data["postprocessing_backend"] == "open3d"
        assert "alignment" in data["fusion_policy"].lower()
        assert "scale normalization" in data["fusion_policy"].lower()

        engines_by_id = {item["engine_id"]: item for item in data["engines"]}
        assert set(engines_by_id.keys()) == {"colmap", "vggt", "pi3"}
        assert engines_by_id["colmap"]["engine_kind"] == "traditional_sfm"
        assert engines_by_id["colmap"]["enabled"] is True
        assert engines_by_id["colmap"]["implemented"] is True

        for ai_id in ("vggt", "pi3"):
            ai_engine = engines_by_id[ai_id]
            assert ai_engine["engine_kind"] == "ai_reconstruction"
            assert ai_engine["enabled"] is False
            assert ai_engine["implemented"] is False
            assert ai_engine["available"] is False
            assert ai_engine["license_review_required"] is True

        seg = data["segmentation"]
        assert seg["engine_id"] == "sam2"
        assert seg["engine_kind"] == "ai_segmentation"
        assert seg["enabled"] is False
        assert seg["implemented"] is False
        assert seg["available"] is False
        assert seg["license_review_required"] is True


def test_disabled_and_unimplemented_ai_engines_rejected_on_job_start(tmp_path: Path) -> None:
    """Verify VGGT and Pi3 cannot be started while disabled or unimplemented."""
    settings = Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "colmap",
    )
    with TestClient(create_app(settings=settings)) as client:
        proj_id = client.post("/api/v1/projects", json={"name": "Hybrid Check"}).json()["project_id"]

        for engine_id in ("vggt", "pi3"):
            resp = client.post(
                f"/api/v1/projects/{proj_id}/reconstructions",
                json={"engine": engine_id},
            )
            assert resp.status_code == 400
            assert "disabled" in resp.json()["detail"].lower()

    enabled_settings = Settings(
        storage_dir=tmp_path / "storage2",
        colmap_workspace_dir=tmp_path / "colmap2",
        enable_vggt_engine=True,
        enable_pi3_engine=True,
    )
    with TestClient(create_app(settings=enabled_settings)) as client:
        proj_id = client.post("/api/v1/projects", json={"name": "Stub Check"}).json()["project_id"]
        for engine_id in ("vggt", "pi3"):
            resp = client.post(
                f"/api/v1/projects/{proj_id}/reconstructions",
                json={"engine": engine_id},
            )
            assert resp.status_code == 501
            assert "not implemented" in resp.json()["detail"].lower()


def test_ai_adapter_stubs_raise_not_implemented(tmp_path: Path) -> None:
    """Verify VGGT, Pi3, and SAM 2 adapters do not fake outputs when invoked directly."""
    settings = Settings(
        storage_dir=tmp_path / "storage",
        colmap_workspace_dir=tmp_path / "colmap",
    )
    proj_resp_id = uuid4()
    job_id = uuid4()
    job_paths = get_colmap_job_paths(settings, proj_resp_id, job_id)

    with pytest.raises(NotImplementedError):
        VggtReconstructionEngine().run(settings, job_paths)
    with pytest.raises(NotImplementedError):
        Pi3ReconstructionEngine().run(settings, job_paths)
    with pytest.raises(NotImplementedError):
        Sam2SegmentationAdapter().segment_directory(settings, tmp_path, tmp_path)
