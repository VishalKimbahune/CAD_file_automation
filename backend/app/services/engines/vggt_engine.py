"""Optional VGGT AI reconstruction adapter stub (disabled and unimplemented in Step 6)."""

from collections.abc import Callable

from ...core.config import Settings
from ...schemas.reconstruction import (
    EngineCapabilitiesResponse,
    ReconstructionEngineKind,
    ReconstructionEngineType,
    ReconstructionSummary,
)
from ..storage_service import ColmapJobPaths
from .base import ReconstructionEngine


class VggtReconstructionEngine(ReconstructionEngine):
    """Interface stub for future VGGT feed-forward 3D reconstruction integration."""

    engine_id: ReconstructionEngineType = "vggt"
    engine_kind: ReconstructionEngineKind = "ai_reconstruction"
    implemented: bool = False
    requires_gpu: bool = True
    estimated_vram_gb: float = 5.5

    def is_enabled(self, settings: Settings) -> bool:
        return settings.enable_vggt_engine

    def check_capabilities(self, settings: Settings) -> EngineCapabilitiesResponse:
        enabled = self.is_enabled(settings)
        return EngineCapabilitiesResponse(
            engine_id=self.engine_id,
            engine_kind=self.engine_kind,
            enabled=enabled,
            implemented=False,
            available=False,
            requires_gpu=self.requires_gpu,
            estimated_vram_gb=self.estimated_vram_gb,
            license_review_required=True,
            license_note="Verify VGGT model and checkpoint license terms before any commercial deployment.",
            detail=(
                "VGGT adapter is disabled by default and not implemented in Step 6 "
                "(no PyTorch/VGGT dependencies or model weights installed)."
                if not enabled
                else "VGGT flag is enabled, but adapter implementation and model weights are not installed in Step 6."
            ),
        )

    def run(
        self,
        settings: Settings,
        job_paths: ColmapJobPaths,
        on_stage: Callable[[str], None] | None = None,
    ) -> ReconstructionSummary:
        raise NotImplementedError(
            "VGGT reconstruction adapter is a design interface only in Step 6; "
            "weights and runtime dependencies are not installed."
        )
