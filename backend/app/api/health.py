"""Root and health check API endpoints."""

from fastapi import APIRouter, Depends, status

from ..core.config import Settings, get_settings
from ..schemas.system import HealthResponse, RootInfoResponse
from ..services.system_service import get_health_status, get_root_info

router = APIRouter(tags=["Health"])


@router.get(
    "/",
    response_model=RootInfoResponse,
    status_code=status.HTTP_200_OK,
    summary="API Root",
    description="Returns basic metadata and navigation links for the API.",
)
def read_root(settings: Settings = Depends(get_settings)) -> RootInfoResponse:
    """Return basic API information."""
    return get_root_info(settings)


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Health Check",
    description="Returns current application health status and version.",
)
def read_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Return application health and version."""
    return get_health_status(settings)
