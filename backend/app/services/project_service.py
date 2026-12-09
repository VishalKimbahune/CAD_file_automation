"""Project creation, listing, and retrieval services."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from ..core.config import Settings
from ..schemas.project import (
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectResponse,
)
from .storage_service import (
    ProjectPaths,
    atomic_write_json,
    ensure_project_directories,
    get_project_paths,
    get_projects_root,
    read_json_file,
)


def _build_project_response(paths: ProjectPaths) -> ProjectResponse:
    """Load project metadata and upload counts into a ProjectResponse."""
    project_data = read_json_file(paths.project_meta_file, None)
    if not isinstance(project_data, dict):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    uploads_data = read_json_file(paths.uploads_meta_file, [])
    if not isinstance(uploads_data, list):
        uploads_data = []

    image_count = sum(1 for item in uploads_data if item.get("media_type") == "image")
    video_count = sum(1 for item in uploads_data if item.get("media_type") == "video")

    return ProjectResponse(
        project_id=UUID(project_data["project_id"]),
        name=project_data["name"],
        description=project_data.get("description"),
        created_at=datetime.fromisoformat(project_data["created_at"]),
        image_count=image_count,
        video_count=video_count,
        total_files=len(uploads_data),
    )


def require_existing_project(settings: Settings, project_id: UUID) -> ProjectPaths:
    """Return validated paths for an existing project or raise HTTP 404."""
    paths = get_project_paths(settings, project_id)
    if not paths.project_meta_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project '{project_id}' was not found.",
        )
    return paths


def create_project(
    settings: Settings,
    payload: ProjectCreateRequest | None = None,
) -> ProjectResponse:
    """Create a new UUID-isolated project directory and initial metadata files."""
    project_id = uuid4()
    paths = get_project_paths(settings, project_id)
    ensure_project_directories(paths)

    project_name = (
        payload.name.strip()
        if payload and payload.name and payload.name.strip()
        else f"project-{str(project_id)[:8]}"
    )
    description = (
        payload.description.strip()
        if payload and payload.description and payload.description.strip()
        else None
    )
    created_at = datetime.now(timezone.utc)

    project_record = {
        "project_id": str(project_id),
        "name": project_name,
        "description": description,
        "created_at": created_at.isoformat(),
    }
    atomic_write_json(paths.project_meta_file, project_record)
    atomic_write_json(paths.uploads_meta_file, [])

    return ProjectResponse(
        project_id=project_id,
        name=project_name,
        description=description,
        created_at=created_at,
        image_count=0,
        video_count=0,
        total_files=0,
    )


def list_projects(settings: Settings) -> ProjectListResponse:
    """List all valid existing projects sorted newest first."""
    projects_root = get_projects_root(settings)
    if not projects_root.exists():
        return ProjectListResponse(projects=[], total=0)

    projects: list[ProjectResponse] = []
    for entry in projects_root.iterdir():
        if not entry.is_dir():
            continue
        try:
            project_id = UUID(entry.name)
        except ValueError:
            continue

        paths = get_project_paths(settings, project_id)
        if not paths.project_meta_file.is_file():
            continue
        projects.append(_build_project_response(paths))

    projects.sort(key=lambda item: item.created_at, reverse=True)
    return ProjectListResponse(projects=projects, total=len(projects))


def get_project(settings: Settings, project_id: UUID) -> ProjectResponse:
    """Retrieve metadata for a single existing project."""
    paths = require_existing_project(settings, project_id)
    return _build_project_response(paths)
