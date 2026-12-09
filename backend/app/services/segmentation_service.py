"""Optional SAM 2 segmentation integration design (disabled and unimplemented in Step 6)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from ..core.config import Settings
from ..schemas.reconstruction import EngineCapabilitiesResponse


@dataclass(frozen=True)
class SegmentationMaskResult:
    """Placeholder contract for foreground object mask generation."""

    source_image: Path
    mask_image: Path | None
    applied: bool


class SegmentationProvider(ABC):
    """Abstract interface for optional foreground segmentation prior to reconstruction."""

    provider_id: str
    implemented: bool = False
    requires_gpu: bool = True
    estimated_vram_gb: float = 0.0

    @abstractmethod
    def check_capabilities(self, settings: Settings) -> EngineCapabilitiesResponse:
        """Inspect whether segmentation is enabled, implemented, and within VRAM budget."""

    @abstractmethod
    def segment_directory(self, settings: Settings, images_dir: Path, masks_dir: Path) -> list[SegmentationMaskResult]:
        """Generate object masks for prepared images."""


class Sam2SegmentationAdapter(SegmentationProvider):
    """Design-only SAM 2 adapter interface (PyTorch and SAM 2 are not installed in Step 6)."""

    provider_id = "sam2"
    implemented = False
    requires_gpu = True
    estimated_vram_gb = 3.5

    def check_capabilities(self, settings: Settings) -> EngineCapabilitiesResponse:
        enabled = settings.enable_sam2_segmentation
        return EngineCapabilitiesResponse(
            engine_id=self.provider_id,
            engine_kind="ai_segmentation",
            enabled=enabled,
            implemented=False,
            available=False,
            requires_gpu=self.requires_gpu,
            estimated_vram_gb=self.estimated_vram_gb,
            license_review_required=True,
            license_note="Verify SAM 2 code (Apache-2.0) and checkpoint terms before any commercial deployment.",
            detail=(
                "SAM 2 segmentation is disabled by default and not implemented in Step 6 "
                "(PyTorch and SAM 2 are not installed)."
                if not enabled
                else "SAM 2 flag is enabled, but PyTorch/SAM 2 dependencies are not installed in Step 6."
            ),
        )

    def segment_directory(self, settings: Settings, images_dir: Path, masks_dir: Path) -> list[SegmentationMaskResult]:
        raise NotImplementedError(
            "SAM 2 segmentation adapter is a design interface only in Step 6; "
            "PyTorch and SAM 2 dependencies are not installed."
        )


def get_segmentation_status(settings: Settings) -> EngineCapabilitiesResponse:
    """Return current status of the optional SAM 2 segmentation adapter."""
    return Sam2SegmentationAdapter().check_capabilities(settings)
