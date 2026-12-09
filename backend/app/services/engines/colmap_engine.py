"""COLMAP traditional Structure-from-Motion engine adapter."""

from collections.abc import Callable

from ...core.config import Settings
from ...schemas.reconstruction import (
    EngineCapabilitiesResponse,
    ReconstructionEngineKind,
    ReconstructionEngineType,
    ReconstructionSummary,
)
from ..colmap_service import check_colmap_status, run_colmap_sfm_pipeline
from ..storage_service import ColmapJobPaths
from .base import ReconstructionEngine


class ColmapReconstructionEngine(ReconstructionEngine):
    """Primary traditional SfM reconstruction adapter powered by COLMAP CLI."""

    engine_id: ReconstructionEngineType = "colmap"
    engine_kind: ReconstructionEngineKind = "traditional_sfm"
    implemented: bool = True
    requires_gpu: bool = False
    estimated_vram_gb: float = 0.0

    def is_enabled(self, settings: Settings) -> bool:
        return True

    def check_capabilities(self, settings: Settings) -> EngineCapabilitiesResponse:
        status_info = check_colmap_status(settings)
        return EngineCapabilitiesResponse(
            engine_id=self.engine_id,
            engine_kind=self.engine_kind,
            enabled=True,
            implemented=True,
            available=status_info.available,
            requires_gpu=settings.colmap_use_gpu,
            estimated_vram_gb=1.5 if settings.colmap_use_gpu else 0.0,
            license_review_required=True,
            license_note="COLMAP uses BSD-3-Clause (verify transitive SIFT/FLANN/CUDA component terms for commercial use).",
            detail=status_info.detail,
        )

    def run(
        self,
        settings: Settings,
        job_paths: ColmapJobPaths,
        on_stage: Callable[[str], None] | None = None,
    ) -> ReconstructionSummary:
        return run_colmap_sfm_pipeline(
            settings=settings,
            job_paths=job_paths,
            on_stage=on_stage,
        )
