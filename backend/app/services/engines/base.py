"""Abstract interface for modular traditional and AI reconstruction engines."""

from abc import ABC, abstractmethod
from collections.abc import Callable

from ...core.config import Settings
from ...schemas.reconstruction import (
    EngineCapabilitiesResponse,
    ReconstructionEngineKind,
    ReconstructionEngineType,
    ReconstructionSummary,
)
from ..storage_service import ColmapJobPaths


class ReconstructionEngine(ABC):
    """Common contract for pluggable 3D reconstruction engines (COLMAP, VGGT, Pi3)."""

    engine_id: ReconstructionEngineType
    engine_kind: ReconstructionEngineKind
    implemented: bool = False
    requires_gpu: bool = False
    estimated_vram_gb: float = 0.0

    @abstractmethod
    def is_enabled(self, settings: Settings) -> bool:
        """Return True if this engine is enabled by application configuration."""

    @abstractmethod
    def check_capabilities(self, settings: Settings) -> EngineCapabilitiesResponse:
        """Inspect engine availability, VRAM estimate, and license requirements."""

    @abstractmethod
    def run(
        self,
        settings: Settings,
        job_paths: ColmapJobPaths,
        on_stage: Callable[[str], None] | None = None,
    ) -> ReconstructionSummary:
        """Execute reconstruction into the isolated job workspace and return common summary."""
