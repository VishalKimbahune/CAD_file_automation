"""Dense Multi-View Stereo (MVS) API v1 endpoints."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status
from fastapi.responses import FileResponse

from ...core.config import Settings, get_settings
from ...schemas.dense import (
    DenseReconstructionCreateRequest,
    DenseReconstructionJobListResponse,
    DenseReconstructionJobResponse,
)
from ...services.dense_reconstruction_service import (
    create_dense_reconstruction_job,
    get_dense_job,
    get_dense_output_file,
    list_dense_jobs,
    run_dense_reconstruction_job,
)

router = APIRouter(
    prefix="/projects/{project_id}/dense-reconstructions",
    tags=["Dense Reconstruction (MVS)"],
)


@router.post(
    "",
    response_model=DenseReconstructionJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start Dense MVS Reconstruction",
    description="Validate sparse camera poses and engine compatibility, then queue dense MVS reconstruction.",
)
def start_dense_reconstruction_endpoint(
    project_id: UUID,
    payload: DenseReconstructionCreateRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> DenseReconstructionJobResponse:
    """Create and queue a dense MVS reconstruction job."""
    job = create_dense_reconstruction_job(
        settings=settings,
        project_id=project_id,
        source_reconstruction_job_id=payload.source_reconstruction_job_id,
        options=payload.options,
    )
    background_tasks.add_task(
        run_dense_reconstruction_job,
        settings,
        project_id,
        job.job_id,
        payload.source_reconstruction_job_id,
        payload.options,
    )
    return job


@router.get(
    "",
    response_model=DenseReconstructionJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Dense Reconstruction Jobs",
    description="List dense MVS jobs for a project.",
)
def list_dense_reconstructions_endpoint(
    project_id: UUID,
    settings: Settings = Depends(get_settings),
) -> DenseReconstructionJobListResponse:
    """List dense MVS reconstruction jobs for a project."""
    return list_dense_jobs(settings=settings, project_id=project_id)


@router.get(
    "/{job_id}",
    response_model=DenseReconstructionJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Dense Reconstruction Job",
    description="Retrieve status, progress stage, and quality report for a dense MVS job.",
)
def get_dense_reconstruction_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> DenseReconstructionJobResponse:
    """Retrieve a single dense MVS job status."""
    return get_dense_job(settings=settings, project_id=project_id, job_id=job_id)


@router.get(
    "/{job_id}/file",
    status_code=status.HTTP_200_OK,
    summary="Download Dense Point-Cloud PLY",
    description="Serve the generated dense MVS PLY point cloud for 3D visualization or download.",
)
def get_dense_reconstruction_file_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve the fused dense point-cloud PLY output of a completed MVS job."""
    ply_path = get_dense_output_file(settings=settings, project_id=project_id, job_id=job_id)
    return FileResponse(
        path=ply_path,
        media_type="application/octet-stream",
        filename=f"{job_id}_dense.ply",
    )
