"""Project management API v1 endpoints."""

from uuid import UUID

from fastapi import APIRouter, Body, Depends, status

from ...core.config import Settings, get_settings
from ...schemas.project import (
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
)
from ...services.project_service import create_project, get_project, list_projects

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Project",
    description="Create a new UUID-isolated project workspace for media uploads.",
)
def create_project_endpoint(
    payload: ProjectCreateRequest | None = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> ProjectResponse:
    """Create a new project."""
    return create_project(settings=settings, payload=payload)


@router.get(
    "",
    response_model=ProjectListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Projects",
    description="List existing projects with uploaded image and video counts.",
)
def list_projects_endpoint(
    settings: Settings = Depends(get_settings),
) -> ProjectListResponse:
    """List all existing projects."""
    return list_projects(settings=settings)


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Project",
    description="Retrieve metadata for a specific project by UUID.",
)
def get_project_endpoint(
    project_id: UUID,
    settings: Settings = Depends(get_settings),
) -> ProjectResponse:
    """Retrieve details for an existing project."""
    return get_project(settings=settings, project_id=project_id)
