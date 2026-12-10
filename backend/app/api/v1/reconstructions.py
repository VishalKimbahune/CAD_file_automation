"""COLMAP and hybrid-engine reconstruction API v1 endpoints."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query, Response, status
from fastapi.responses import FileResponse

from ...core.config import Settings, get_settings
from ...schemas.dense import SparseReadinessAssessment
from ...schemas.reconstruction import (
    ReconstructionCreateRequest,
    ReconstructionJobListResponse,
    ReconstructionJobResponse,
    ReconstructionResultResponse,
)
from ...services.dense_reconstruction_service import assess_sparse_reconstruction_for_dense
from ...services.reconstruction_service import (
    create_reconstruction_job,
    get_reconstruction_architectural_report,
    get_reconstruction_inputs_summary,
    get_reconstruction_job,
    get_reconstruction_logs_summary,
    get_reconstruction_media_analysis,
    get_reconstruction_prepared_image_file,
    get_reconstruction_result,
    get_reconstruction_sparse_ply,
    list_reconstruction_jobs,
    list_reconstruction_prepared_images,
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


@router.get(
    "/{job_id}/sparse-ply",
    status_code=status.HTTP_200_OK,
    summary="Download Sparse Reconstruction PLY",
    description="Export the validated COLMAP sparse 3D points with RGB vertex colors as a PLY point cloud.",
)
def get_reconstruction_sparse_ply_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> Response:
    """Serve real COLMAP sparse points3D exported read-only as a standard PLY file."""
    ply_bytes = get_reconstruction_sparse_ply(settings=settings, project_id=project_id, job_id=job_id)
    return Response(
        content=ply_bytes,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{job_id}_sparse.ply"'},
    )


@router.get(
    "/{job_id}/inputs",
    status_code=status.HTTP_200_OK,
    summary="Get Reconstruction Input Photograph Mapping",
    description="Identify which uploaded project photographs were included in and registered by a reconstruction job.",
)
def get_reconstruction_inputs_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return uploaded photograph IDs associated with a reconstruction job."""
    return get_reconstruction_inputs_summary(
        settings=settings, project_id=project_id, job_id=job_id
    )


@router.get(
    "/{job_id}/dense-readiness",
    response_model=SparseReadinessAssessment,
    status_code=status.HTTP_200_OK,
    summary="Assess Sparse Reconstruction for Dense MVS",
    description="Evaluate camera registration count, sparse points, and coverage before starting dense MVS.",
)
def get_sparse_dense_readiness_endpoint(
    project_id: UUID,
    job_id: UUID,
    min_registered_cameras: int | None = Query(default=None, ge=2, le=200),
    min_sparse_points: int | None = Query(default=None, ge=10, le=500000),
    settings: Settings = Depends(get_settings),
) -> SparseReadinessAssessment:
    """Evaluate sparse reconstruction suitability for downstream dense MVS."""
    return assess_sparse_reconstruction_for_dense(
        settings=settings,
        project_id=project_id,
        source_reconstruction_job_id=job_id,
        min_registered_cameras=min_registered_cameras,
        min_sparse_points=min_sparse_points,
    )


@router.get(
    "/{job_id}/prepared-images",
    status_code=status.HTTP_200_OK,
    summary="List Prepared Reconstruction Images",
    description="List prepared photos and extracted video frames produced for a reconstruction job.",
)
def list_prepared_images_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> dict:
    """List prepared image filenames generated during media preparation."""
    return list_reconstruction_prepared_images(
        settings=settings, project_id=project_id, job_id=job_id
    )


@router.get(
    "/{job_id}/prepared-images/{filename}",
    status_code=status.HTTP_200_OK,
    summary="Serve Prepared Reconstruction Image",
    description="Serve a single prepared photo or extracted video frame (or thumbnail) from a reconstruction workspace.",
)
def get_prepared_image_file_endpoint(
    project_id: UUID,
    job_id: UUID,
    filename: str,
    thumbnail: bool = Query(default=False, description="Serve cached lightweight thumbnail if available"),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve a prepared reconstruction image safely within the project workspace."""
    path = get_reconstruction_prepared_image_file(
        settings=settings,
        project_id=project_id,
        job_id=job_id,
        filename=filename,
        thumbnail=thumbnail,
    )
    media_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(path=path, media_type=media_type, filename=path.name)


@router.get(
    "/{job_id}/media-analysis",
    status_code=status.HTTP_200_OK,
    summary="Get Video Diagnostics & Scene Classification",
    description="Retrieve video decode telemetry, frame sharpness statistics, and automatic scene classification.",
)
def get_reconstruction_media_analysis_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return prepared media diagnostics and scene routing classification."""
    return get_reconstruction_media_analysis(
        settings=settings, project_id=project_id, job_id=job_id
    )


@router.get(
    "/{job_id}/architectural-report",
    status_code=status.HTTP_200_OK,
    summary="Get Indoor Room Architectural Report",
    description="Retrieve detected floor, ceiling, walls, inferred openings, and fixture clusters for room scans.",
)
def get_reconstruction_architectural_report_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return architectural room geometry report when generated for an indoor room job."""
    return get_reconstruction_architectural_report(
        settings=settings, project_id=project_id, job_id=job_id
    )


@router.get(
    "/{job_id}/logs",
    status_code=status.HTTP_200_OK,
    summary="Get Reconstruction Stage Logs",
    description="Retrieve bounded tail excerpts of COLMAP stage logs for advanced diagnostics.",
)
def get_reconstruction_logs_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> dict:
    """Return bounded log tails without exposing server filesystem paths."""
    return get_reconstruction_logs_summary(
        settings=settings, project_id=project_id, job_id=job_id
    )
