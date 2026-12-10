"""Registry for modular dense 3D reconstruction (MVS) engines."""

from ...core.config import Settings
from ...schemas.dense import DenseEngineId, DenseEnginesStatusResponse
from .base import DenseMvsEngine, DenseMvsError
from .colmap_mvs_engine import ColmapMvsDenseEngine
from .openmvs_engine import OpenMvsDenseEngine

_ENGINES: dict[DenseEngineId, DenseMvsEngine] = {
    "colmap_mvs": ColmapMvsDenseEngine(),
    "openmvs": OpenMvsDenseEngine(),
}


def get_dense_engine(engine_id: DenseEngineId) -> DenseMvsEngine:
    """Return dense MVS adapter by ID."""
    return _ENGINES[engine_id]


def get_dense_engines_status(settings: Settings) -> DenseEnginesStatusResponse:
    """Evaluate real capabilities across all configured dense MVS engines."""
    caps = [engine.check_capabilities(settings) for engine in _ENGINES.values()]
    ready = [c.engine_id for c in caps if c.can_run_dense]
    return DenseEnginesStatusResponse(
        recommended_engine=ready[0] if ready else None,
        engines=caps,
    )


__all__ = [
    "ColmapMvsDenseEngine",
    "DenseMvsEngine",
    "DenseMvsError",
    "OpenMvsDenseEngine",
    "get_dense_engine",
    "get_dense_engines_status",
]
