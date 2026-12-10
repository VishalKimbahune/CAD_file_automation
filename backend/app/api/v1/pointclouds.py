"""Open3D point-cloud processing API v1 endpoints."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile, status
from fastapi.responses import FileResponse

from ...core.config import Settings, get_settings
from ...schemas.pointcloud import (
    PointCloudJobListResponse,
    PointCloudJobResponse,
    PointCloudOutputMetadataResponse,
    PointCloudProcessingOptions,
)
from ...services.pointcloud_service import (
    create_pointcloud_job,
    get_pointcloud_job,
    get_pointcloud_output_file,
    get_pointcloud_output_metadata,
    list_pointcloud_jobs,
    run_pointcloud_job,
)

router = APIRouter(prefix="/projects/{project_id}/point-clouds", tags=["Point Clouds"])


def _parse_processing_options(
    enable_voxel_downsampling: bool = Form(default=True),
    voxel_size: float = Form(default=0.01, gt=0.0, le=100.0),
    enable_statistical_outlier_removal: bool = Form(default=True),
    stat_nb_neighbors: int = Form(default=20, ge=1, le=500),
    stat_std_ratio: float = Form(default=2.0, gt=0.0, le=50.0),
    enable_radius_outlier_removal: bool = Form(default=False),
    radius_nb_points: int = Form(default=8, ge=1, le=500),
    radius: float = Form(default=0.05, gt=0.0, le=100.0),
    estimate_normals: bool = Form(default=True),
    normal_radius: float = Form(default=0.1, gt=0.0, le=100.0),
    normal_max_nn: int = Form(default=30, ge=3, le=500),
    orient_normals: bool = Form(default=True),
    normal_orientation_k: int = Form(default=10, ge=3, le=100),
) -> PointCloudProcessingOptions:
    """Validate multipart form options into PointCloudProcessingOptions."""
    return PointCloudProcessingOptions(
        voxel_size=voxel_size if enable_voxel_downsampling else None,
        enable_statistical_outlier_removal=enable_statistical_outlier_removal,
        stat_nb_neighbors=stat_nb_neighbors,
        stat_std_ratio=stat_std_ratio,
        enable_radius_outlier_removal=enable_radius_outlier_removal,
        radius_nb_points=radius_nb_points,
        radius=radius,
        estimate_normals=estimate_normals,
        normal_radius=normal_radius,
        normal_max_nn=normal_max_nn,
        orient_normals=orient_normals,
        normal_orientation_k=normal_orientation_k,
    )


@router.post(
    "",
    response_model=PointCloudJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Process Uploaded Point Cloud",
    description="Upload a PLY, PCD, or XYZ point cloud and queue Open3D filtering and normal estimation.",
)
async def process_pointcloud_endpoint(
    project_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    options: PointCloudProcessingOptions = Depends(_parse_processing_options),
    settings: Settings = Depends(get_settings),
) -> PointCloudJobResponse:
    """Validate/stream point-cloud upload and schedule Open3D processing."""
    job, input_path, input_format = await create_pointcloud_job(
        settings=settings,
        project_id=project_id,
        upload_file=file,
        options=options,
    )
    background_tasks.add_task(
        run_pointcloud_job,
        settings,
        project_id,
        job.job_id,
        input_path,
        input_format,
        options,
    )
    return job


@router.get(
    "",
    response_model=PointCloudJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Point-Cloud Jobs",
    description="List Open3D point-cloud processing jobs for a project.",
)
def list_pointclouds_endpoint(
    project_id: UUID,
    settings: Settings = Depends(get_settings),
) -> PointCloudJobListResponse:
    """List point-cloud processing jobs belonging to a project."""
    return list_pointcloud_jobs(settings=settings, project_id=project_id)


@router.get(
    "/{job_id}",
    response_model=PointCloudJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Point-Cloud Job Status",
    description="Retrieve status, input/output bounding box, and filtering statistics for a job.",
)
def get_pointcloud_job_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> PointCloudJobResponse:
    """Retrieve a point-cloud processing job's status and statistics."""
    return get_pointcloud_job(settings=settings, project_id=project_id, job_id=job_id)


@router.get(
    "/{job_id}/output",
    response_model=PointCloudOutputMetadataResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Processed Point-Cloud Metadata",
    description="Retrieve metadata and geometric summary for the saved processed PLY output.",
)
def get_pointcloud_output_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> PointCloudOutputMetadataResponse:
    """Return validated processed PLY output metadata for a completed job."""
    return get_pointcloud_output_metadata(settings=settings, project_id=project_id, job_id=job_id)


@router.get(
    "/{job_id}/file",
    status_code=status.HTTP_200_OK,
    summary="Download Processed Point-Cloud PLY",
    description="Serve the processed PLY point-cloud artifact for 3D visualization or download.",
)
def get_pointcloud_file_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve the processed PLY file belonging to a completed point-cloud job."""
    ply_path = get_pointcloud_output_file(settings=settings, project_id=project_id, job_id=job_id)
    return FileResponse(
        path=ply_path,
        media_type="application/octet-stream",
        filename=f"{job_id}_processed.ply",
    )
