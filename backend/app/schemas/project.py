"""Pydantic schemas for project management endpoints."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    """Optional payload for creating a new reconstruction project."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Optional human-readable project name",
    )
    description: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional project description",
    )


class ProjectResponse(BaseModel):
    """Project summary metadata returned by API endpoints."""

    project_id: UUID = Field(..., description="Unique project UUID")
    name: str = Field(..., description="Project name")
    description: str | None = Field(default=None, description="Project description")
    created_at: datetime = Field(..., description="UTC creation timestamp")
    image_count: int = Field(default=0, ge=0, description="Number of uploaded images")
    video_count: int = Field(default=0, ge=0, description="Number of uploaded videos")
    total_files: int = Field(default=0, ge=0, description="Total uploaded files")


class ProjectListResponse(BaseModel):
    """Paginated/summary list of existing projects."""

    projects: list[ProjectResponse] = Field(default_factory=list)
    total: int = Field(default=0, ge=0)
