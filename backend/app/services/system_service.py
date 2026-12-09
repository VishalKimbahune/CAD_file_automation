"""Business logic for system metadata and health checks."""

import platform

from ..core.config import Settings
from ..schemas.system import HealthResponse, RootInfoResponse, SystemInfoResponse


def get_root_info(settings: Settings) -> RootInfoResponse:
    """Build basic API metadata response."""
    return RootInfoResponse(
        name=settings.app_name,
        version=settings.app_version,
        description=settings.app_description,
        docs_url="/docs",
        health_url="/health",
    )


def get_health_status(settings: Settings) -> HealthResponse:
    """Build application health response."""
    return HealthResponse(
        status="healthy",
        version=settings.app_version,
        environment=settings.app_env,
    )


def get_system_info(settings: Settings) -> SystemInfoResponse:
    """Build safe system runtime information without exposing secrets or paths."""
    return SystemInfoResponse(
        application=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        python_version=platform.python_version(),
        platform=f"{platform.system()} ({platform.machine()})",
    )
