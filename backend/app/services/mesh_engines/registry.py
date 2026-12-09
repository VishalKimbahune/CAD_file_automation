"""Registry for verified mesh reconstruction engines."""

from fastapi import HTTPException, status

from ...schemas.mesh import MeshAlgorithm, MeshAlgorithmInfo
from .alpha_shape_engine import AlphaShapeMeshEngine
from .ball_pivoting_engine import BallPivotingMeshEngine
from .base import MeshReconstructionEngine
from .poisson_engine import PoissonMeshEngine

_MESH_ENGINES: dict[MeshAlgorithm, MeshReconstructionEngine] = {
    "poisson": PoissonMeshEngine(),
    "ball_pivoting": BallPivotingMeshEngine(),
    "alpha_shape": AlphaShapeMeshEngine(),
}


def get_mesh_engine(algorithm: MeshAlgorithm) -> MeshReconstructionEngine:
    """Resolve a verified mesh reconstruction engine by algorithm name."""
    engine = _MESH_ENGINES.get(algorithm)
    if engine is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported mesh reconstruction algorithm '{algorithm}'.",
        )
    return engine


def list_mesh_algorithms() -> list[MeshAlgorithmInfo]:
    """Return metadata for all verified mesh reconstruction engines."""
    return [
        MeshAlgorithmInfo(
            algorithm=engine.algorithm_id,
            extrapolates_gaps=engine.extrapolates_gaps,
            requires_normals=engine.requires_normals,
            description=engine.description,
        )
        for engine in _MESH_ENGINES.values()
    ]
