"""Top-level API router registration."""

from fastapi import APIRouter

from .health import router as health_router
from .v1 import v1_router


def create_api_router(api_v1_prefix: str = "/api/v1") -> APIRouter:
    """Assemble root and versioned API routers."""
    router = APIRouter()
    router.include_router(health_router)
    router.include_router(v1_router, prefix=api_v1_prefix)
    return router
