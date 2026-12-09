"""Image and video upload API v1 endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status

from ...core.config import Settings, get_settings
from ...schemas.upload import (
    DeleteUploadResponse,
    UploadBatchResponse,
    UploadListResponse,
)
from ...services.upload_service import (
    delete_project_upload,
    list_project_uploads,
    upload_project_files,
)

router = APIRouter(prefix="/projects/{project_id}/uploads", tags=["Uploads"])


@router.post(
    "",
    response_model=UploadBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload Project Media",
    description="Stream and validate multiple image and/or video files for a project.",
)
async def upload_files_endpoint(
    project_id: UUID,
    files: list[UploadFile] = File(...),
    settings: Settings = Depends(get_settings),
) -> UploadBatchResponse:
    """Upload one or more image/video files into a project."""
    return await upload_project_files(settings=settings, project_id=project_id, files=files)


@router.get(
    "",
    response_model=UploadListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Project Uploads",
    description="List uploaded file metadata for a specific project.",
)
def list_uploads_endpoint(
    project_id: UUID,
    settings: Settings = Depends(get_settings),
) -> UploadListResponse:
    """List uploaded files for a project."""
    return list_project_uploads(settings=settings, project_id=project_id)


@router.delete(
    "/{file_id}",
    response_model=DeleteUploadResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Project Upload",
    description="Delete an uploaded file and remove its metadata entry.",
)
def delete_upload_endpoint(
    project_id: UUID,
    file_id: UUID,
    settings: Settings = Depends(get_settings),
) -> DeleteUploadResponse:
    """Delete an uploaded file from a project."""
    return delete_project_upload(settings=settings, project_id=project_id, file_id=file_id)
