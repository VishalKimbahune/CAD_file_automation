"""Registry and VRAM/concurrency policy for hybrid reconstruction engines."""

import threading

from fastapi import HTTPException, status

from ...core.config import Settings
from ...schemas.reconstruction import (
    HybridEnginesStatusResponse,
    ReconstructionEngineType,
)
from ..segmentation_service import get_segmentation_status
from .base import ReconstructionEngine
from .colmap_engine import ColmapReconstructionEngine
from .pi3_engine import Pi3ReconstructionEngine
from .vggt_engine import VggtReconstructionEngine

# Serializes GPU-heavy model execution so 6-8 GB VRAM systems never run two AI models simultaneously.
GPU_MODEL_EXECUTION_LOCK = threading.Lock()

_ENGINES: dict[ReconstructionEngineType, ReconstructionEngine] = {
    "colmap": ColmapReconstructionEngine(),
    "vggt": VggtReconstructionEngine(),
    "pi3": Pi3ReconstructionEngine(),
}


def get_reconstruction_engine(engine_id: ReconstructionEngineType) -> ReconstructionEngine:
    """Resolve a registered reconstruction engine adapter by ID."""
    engine = _ENGINES.get(engine_id)
    if engine is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown reconstruction engine '{engine_id}'.",
        )
    return engine


def validate_engine_ready_for_job(
    settings: Settings,
    engine_id: ReconstructionEngineType,
) -> ReconstructionEngine:
    """Ensure the requested engine is enabled, implemented, and fits VRAM policy."""
    engine = get_reconstruction_engine(engine_id)
    if not engine.is_enabled(settings):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Reconstruction engine '{engine_id}' is disabled by configuration. "
                f"Use the primary 'colmap' engine."
            ),
        )
    if not engine.implemented:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                f"Reconstruction engine '{engine_id}' is an interface stub only and is not "
                f"implemented in Step 6. Use 'colmap'."
            ),
        )
    if engine.requires_gpu and engine.estimated_vram_gb > settings.gpu_vram_budget_gb:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Engine '{engine_id}' requires ~{engine.estimated_vram_gb} GB VRAM, exceeding "
                f"configured budget ({settings.gpu_vram_budget_gb} GB)."
            ),
        )
    return engine


def get_hybrid_engines_status(settings: Settings) -> HybridEnginesStatusResponse:
    """Return capabilities and readiness across COLMAP, optional AI engines, and SAM 2."""
    return HybridEnginesStatusResponse(
        default_engine=settings.default_reconstruction_engine,
        gpu_vram_budget_gb=settings.gpu_vram_budget_gb,
        allow_concurrent_gpu_models=settings.allow_concurrent_gpu_models,
        postprocessing_backend="open3d",
        fusion_policy=(
            "Outputs from traditional SfM (COLMAP) and AI reconstruction (VGGT/Pi3) "
            "use distinct coordinate frames and scales and must undergo alignment, "
            "scale normalization, and compatibility checks via Open3D before any fusion."
        ),
        engines=[engine.check_capabilities(settings) for engine in _ENGINES.values()],
        segmentation=get_segmentation_status(settings),
    )
