"""COLMAP and hybrid-engine reconstruction API v1 endpoints."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, status

from ...core.config import Settings, get_settings
from ...schemas.reconstruction import (
    ReconstructionCreateRequest,
    ReconstructionJobListResponse,
    ReconstructionJobResponse,
    ReconstructionResultResponse,
)
from ...services.reconstruction_service import (
    create_reconstruction_job,
    get_reconstruction_job,
    get_reconstruction_result,
    list_reconstruction_jobs,
    run_reconstruction_job,
)

router = APIRouter(prefix="/projects/{project_id}/reconstructions", tags=["Reconstructions"])


@router.post(
    "",
    response_model=ReconstructionJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start Reconstruction Job",
    description="Queue a reconstruction job using the primary COLMAP engine (or an enabled engine adapter).",
)
def start_reconstruction_endpoint(
    project_id: UUID,
    background_tasks: BackgroundTasks,
    payload: ReconstructionCreateRequest | None = Body(default=None),
    settings: Settings = Depends(get_settings),
) -> ReconstructionJobResponse:
    """Create and queue a reconstruction job without blocking the HTTP request."""
    requested_engine = payload.engine if payload is not None else None
    job = create_reconstruction_job(
        settings=settings,
        project_id=project_id,
        engine_id=requested_engine,
    )
    background_tasks.add_task(run_reconstruction_job, settings, project_id, job.job_id)
    return job


@router.get(
    "",
    response_model=ReconstructionJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Reconstruction Jobs",
    description="List reconstruction jobs and their statuses for a project.",
)
def list_reconstructions_endpoint(
    project_id: UUID,
    settings: Settings = Depends(get_settings),
) -> ReconstructionJobListResponse:
    """List reconstruction jobs belonging to a project."""
    return list_reconstruction_jobs(settings=settings, project_id=project_id)


@router.get(
    "/{job_id}",
    response_model=ReconstructionJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Reconstruction Job Status",
    description="Retrieve current status and stage progress for a reconstruction job.",
)
def get_reconstruction_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> ReconstructionJobResponse:
    """Retrieve a reconstruction job's status and progress."""
    return get_reconstruction_job(settings=settings, project_id=project_id, job_id=job_id)


@router.get(
    "/{job_id}/result",
    response_model=ReconstructionResultResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Reconstruction Result",
    description="Retrieve validated sparse reconstruction statistics for a completed job.",
)
def get_reconstruction_result_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> ReconstructionResultResponse:
    """Return validated sparse reconstruction summary when completed."""
    return get_reconstruction_result(settings=settings, project_id=project_id, job_id=job_id)
