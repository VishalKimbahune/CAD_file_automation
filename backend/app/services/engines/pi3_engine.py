"""Optional Pi3 AI reconstruction adapter stub (disabled and unimplemented in Step 6)."""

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


class Pi3ReconstructionEngine(ReconstructionEngine):
    """Interface stub for future Pi3 AI-based 3D reconstruction integration."""

    engine_id: ReconstructionEngineType = "pi3"
    engine_kind: ReconstructionEngineKind = "ai_reconstruction"
    implemented: bool = False
    requires_gpu: bool = True
    estimated_vram_gb: float = 5.5

    def is_enabled(self, settings: Settings) -> bool:
        return settings.enable_pi3_engine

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
            license_note="Verify Pi3 model and checkpoint license terms before any commercial deployment.",
            detail=(
                "Pi3 adapter is disabled by default and not implemented in Step 6 "
                "(no PyTorch/Pi3 dependencies or model weights installed)."
                if not enabled
                else "Pi3 flag is enabled, but adapter implementation and model weights are not installed in Step 6."
            ),
        )

    def run(
        self,
        settings: Settings,
        job_paths: ColmapJobPaths,
        on_stage: Callable[[str], None] | None = None,
    ) -> ReconstructionSummary:
        raise NotImplementedError(
            "Pi3 reconstruction adapter is a design interface only in Step 6; "
            "weights and runtime dependencies are not installed."
        )
