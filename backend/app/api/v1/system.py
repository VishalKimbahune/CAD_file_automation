"""System information, COLMAP status, and hybrid engine capability API v1 endpoints."""

from fastapi import APIRouter, Depends, status

from ...core.config import Settings, get_settings
from ...schemas.dense import DenseEnginesStatusResponse
from ...schemas.mesh import MeshAlgorithmInfo
from ...schemas.reconstruction import ColmapStatusResponse, HybridEnginesStatusResponse
from ...schemas.system import SystemInfoResponse
from ...services.colmap_service import check_colmap_status
from ...services.dense_engines import get_dense_engines_status
from ...services.engines import get_hybrid_engines_status
from ...services.mesh_engines import list_mesh_algorithms
from ...services.system_service import get_system_info

router = APIRouter(prefix="/system", tags=["System"])


@router.get(
    "/info",
    response_model=SystemInfoResponse,
    status_code=status.HTTP_200_OK,
    summary="System Information",
    description="Returns safe application and Python runtime information.",
)
def read_system_info(settings: Settings = Depends(get_settings)) -> SystemInfoResponse:
    """Return safe system information."""
    return get_system_info(settings)


@router.get(
    "/colmap-status",
    response_model=ColmapStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="COLMAP Availability",
    description="Checks whether the configured COLMAP CLI executable is available.",
)
def read_colmap_status(settings: Settings = Depends(get_settings)) -> ColmapStatusResponse:
    """Return COLMAP availability and version without exposing server paths."""
    return check_colmap_status(settings)


@router.get(
    "/engines",
    response_model=HybridEnginesStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Hybrid Reconstruction Engines",
    description="Returns availability, VRAM policy, and license-review notices for COLMAP, VGGT, Pi3, and SAM 2.",
)
def read_hybrid_engines_status(
    settings: Settings = Depends(get_settings),
) -> HybridEnginesStatusResponse:
    """Return modular reconstruction engine and segmentation capability status."""
    return get_hybrid_engines_status(settings)


@router.get(
    "/mesh-algorithms",
    response_model=list[MeshAlgorithmInfo],
    status_code=status.HTTP_200_OK,
    summary="Available Mesh Algorithms",
    description="List verified surface reconstruction engines supported for Step 8 meshing.",
)
def read_mesh_algorithms() -> list[MeshAlgorithmInfo]:
    """Return verified available mesh reconstruction algorithms."""
    return list_mesh_algorithms()


@router.get(
    "/dense-engines",
    response_model=DenseEnginesStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Dense MVS Engine Capabilities",
    description="Check whether installed COLMAP MVS / OpenMVS engines support dense depth estimation and fusion.",
)
def read_dense_engines_status(
    settings: Settings = Depends(get_settings),
) -> DenseEnginesStatusResponse:
    """Return real dense MVS engine compatibility, CUDA presence, and setup notices."""
    return get_dense_engines_status(settings)
