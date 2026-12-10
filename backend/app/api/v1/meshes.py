"""Mesh reconstruction and optimization API v1 endpoints."""

import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse

from ...core.config import Settings, get_settings
from ...schemas.mesh import (
    MeshAlgorithm,
    MeshJobListResponse,
    MeshJobResponse,
    MeshOutputMetadataResponse,
    MeshReconstructionOptions,
)
from ...services.mesh_service import (
    create_mesh_job,
    get_mesh_job,
    get_mesh_output_file,
    get_mesh_output_metadata,
    list_mesh_jobs,
    run_mesh_job,
)

router = APIRouter(prefix="/projects/{project_id}/meshes", tags=["Meshes"])


def _parse_radii(raw: str | None) -> list[float] | None:
    if raw is None or not raw.strip():
        return None
    stripped = raw.strip()
    try:
        if stripped.startswith("["):
            parsed = json.loads(stripped)
            if not isinstance(parsed, list):
                raise ValueError("Expected list")
            radii = [float(item) for item in parsed]
        else:
            radii = [float(part.strip()) for part in stripped.split(",") if part.strip()]
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid ball_pivoting_radii format; provide comma-separated positive numbers.",
        ) from exc

    if not radii or any(r <= 0.0 for r in radii):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="All ball_pivoting_radii values must be positive numbers.",
        )
    return radii


def _parse_mesh_options(
    algorithm: MeshAlgorithm = Form(default="poisson"),
    poisson_depth: int = Form(default=8, ge=4, le=12),
    poisson_scale: float = Form(default=1.1, gt=1.0, le=2.0),
    enable_poisson_trim: bool = Form(default=True),
    poisson_density_trim_quantile: float = Form(default=0.05, ge=0.0, lt=0.5),
    ball_pivoting_radii: str | None = Form(default=None),
    alpha: float | None = Form(default=None, gt=0.0, le=1000.0),
    preserve_sharp_features: bool = Form(default=True),
    taubin_smooth_iterations: int = Form(default=0, ge=0, le=20),
    remove_isolated_small_components: bool = Form(default=True),
    min_component_triangle_ratio: float = Form(default=0.02, ge=0.0, lt=0.5),
    decimation_target_triangles: int | None = Form(default=None, ge=100),
    export_preview_glb: bool = Form(default=True),
) -> MeshReconstructionOptions:
    """Parse and validate multipart form options for mesh reconstruction."""
    return MeshReconstructionOptions(
        algorithm=algorithm,
        poisson_depth=poisson_depth,
        poisson_scale=poisson_scale,
        poisson_density_trim_quantile=(
            poisson_density_trim_quantile if enable_poisson_trim else None
        ),
        ball_pivoting_radii=_parse_radii(ball_pivoting_radii),
        alpha=alpha,
        preserve_sharp_features=preserve_sharp_features,
        taubin_smooth_iterations=taubin_smooth_iterations,
        remove_isolated_small_components=remove_isolated_small_components,
        min_component_triangle_ratio=min_component_triangle_ratio,
        decimation_target_triangles=decimation_target_triangles,
        export_preview_glb=export_preview_glb,
    )


@router.post(
    "",
    response_model=MeshJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Reconstruct & Optimize Mesh",
    description=(
        "Generate and validate a surface mesh from a completed Step 7 point-cloud job "
        "or an uploaded PLY/PCD/XYZ point cloud."
    ),
)
async def create_mesh_endpoint(
    project_id: UUID,
    background_tasks: BackgroundTasks,
    source_pointcloud_job_id: UUID | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    options: MeshReconstructionOptions = Depends(_parse_mesh_options),
    settings: Settings = Depends(get_settings),
) -> MeshJobResponse:
    """Validate input point cloud and queue surface reconstruction + quality evaluation."""
    job, input_path, input_format, measured_source = await create_mesh_job(
        settings=settings,
        project_id=project_id,
        options=options,
        source_pointcloud_job_id=source_pointcloud_job_id,
        upload_file=file,
    )
    background_tasks.add_task(
        run_mesh_job,
        settings,
        project_id,
        job.job_id,
        input_path,
        input_format,
        measured_source,
        options,
    )
    return job


@router.get(
    "",
    response_model=MeshJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Mesh Jobs",
    description="List mesh reconstruction and optimization jobs for a project.",
)
def list_meshes_endpoint(
    project_id: UUID,
    settings: Settings = Depends(get_settings),
) -> MeshJobListResponse:
    """List mesh jobs belonging to a project."""
    return list_mesh_jobs(settings=settings, project_id=project_id)


@router.get(
    "/{job_id}",
    response_model=MeshJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Mesh Job Status",
    description="Retrieve mesh job status, quality metrics, provenance, and CAD strategy profile.",
)
def get_mesh_job_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> MeshJobResponse:
    """Retrieve status and quality metrics for a mesh job."""
    return get_mesh_job(settings=settings, project_id=project_id, job_id=job_id)


@router.get(
    "/{job_id}/output",
    response_model=MeshOutputMetadataResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Mesh Output Metadata",
    description="Retrieve validated output files, deviation report, and CAD routing profile.",
)
def get_mesh_output_endpoint(
    project_id: UUID,
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> MeshOutputMetadataResponse:
    """Return validated mesh output metadata for a completed job."""
    return get_mesh_output_metadata(settings=settings, project_id=project_id, job_id=job_id)


@router.get(
    "/{job_id}/file",
    status_code=status.HTTP_200_OK,
    summary="Download Mesh Artifact File",
    description="Serve the optimized PLY, raw PLY, GLB preview, or STL mesh artifact if available.",
)
def get_mesh_file_endpoint(
    project_id: UUID,
    job_id: UUID,
    variant: Literal["optimized", "raw", "glb", "stl"] = Query(default="optimized"),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve a completed mesh job's 3D geometry file cleanly within project storage."""
    target_path, media_type, filename = get_mesh_output_file(
        settings=settings, project_id=project_id, job_id=job_id, variant=variant
    )
    return FileResponse(
        path=target_path,
        media_type=media_type,
        filename=filename,
    )
