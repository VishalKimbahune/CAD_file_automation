"""Pydantic schemas for image and video upload endpoints."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class UploadMetadataResponse(BaseModel):
    """Metadata for a single uploaded image or video file."""

    file_id: UUID = Field(..., description="Unique uploaded file UUID")
    project_id: UUID = Field(..., description="Owning project UUID")
    original_filename: str = Field(..., description="Sanitized original client filename")
    stored_filename: str = Field(..., description="Server-generated unique filename")
    media_type: Literal["image", "video"] = Field(..., description="Classified media category")
    content_type: str = Field(..., description="Normalized MIME content type")
    file_size: int = Field(..., ge=1, description="Stored file size in bytes")
    uploaded_at: datetime = Field(..., description="UTC upload timestamp")


class UploadBatchResponse(BaseModel):
    """Response returned after successfully uploading one or more files."""

    project_id: UUID
    uploaded_count: int = Field(..., ge=1)
    files: list[UploadMetadataResponse]


class UploadListResponse(BaseModel):
    """List of uploaded files for a given project."""

    project_id: UUID
    total: int = Field(..., ge=0)
    files: list[UploadMetadataResponse]


class DeleteUploadResponse(BaseModel):
    """Confirmation returned after deleting an uploaded file and its metadata."""

    project_id: UUID
    file_id: UUID
    deleted: bool = True
    message: str
