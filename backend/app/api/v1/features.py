"""Geometric understanding and feature recognition API v1 endpoints."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, status

from ...core.config import Settings, get_settings
from ...schemas.features import (
    FeatureRecognitionJobListResponse,
    FeatureRecognitionJobResponse,
    FeatureRecognitionReportResponse,
    FeatureRecognitionRequest,
)
from ...services.feature_recognition_service import (
    create_feature_job,
    get_feature_job,
    get_feature_report,
    list_feature_jobs,
    run_feature_job,
)

router = APIRouter(prefix="/projects/{project_id}/features", tags=["Features"])


@router.post(
    "",
    response_model=FeatureRecognitionJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start Feature Recognition",
    description="Analyze a completed Step 8 mesh job to detect geometric features and CAD readiness.",
)
def start_feature_recognition_endpoint(
    project_id: UUID,
    payload: FeatureRecognitionRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> FeatureRecognitionJobResponse:
    """Validate mesh job and queue geometric feature recognition."""
    job, source_mesh_path, source_mesh_rel = create_feature_job(
        settings=settings,
        project_id=project_id,
        mesh_job_id=payload.mesh_job_id,
        options=payload.options,
    )
    background_tasks.add_task(
        run_feature_job,
        settings,
        project_id,
        job.job_id,
        payload.mesh_job_id,
        source_mesh_path,
        source_mesh_rel,
        payload.options,
    )
    return job


@router.get(
    "",
    response_model=FeatureRecognitionJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Feature Recognition Jobs",
    description="List geometric feature recognition jobs for a project.",
)
def list_feature_jobs_endpoint(
    project_id: UUID,
    settings: Settings = Depends(get_settings),
) -> FeatureRecognitionJobListResponse:
    """List feature recognition jobs belonging to a project."""
    return list_feature_jobs(settings=settings, project_id=project_id)


@router.get(
    "/{job_id}",
    response_model=FeatureRecognitionJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Feature Recognition Job",
    description="Retrieve status and summary metrics for a feature recognition job.",
)
def get_feature_job_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> FeatureRecognitionJobResponse:
    """Retrieve feature recognition job status and high-level results."""
    return get_feature_job(settings=settings, project_id=project_id, job_id=job_id)


@router.get(
    "/{job_id}/report",
    response_model=FeatureRecognitionReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Feature & CAD-Readiness Report",
    description="Retrieve detected features, segmentation regions, symmetry, and CAD-readiness report.",
)
def get_feature_report_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> FeatureRecognitionReportResponse:
    """Retrieve complete feature recognition report for a completed job."""
    return get_feature_report(settings=settings, project_id=project_id, job_id=job_id)
