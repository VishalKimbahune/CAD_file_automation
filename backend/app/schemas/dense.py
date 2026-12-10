"""Pydantic schemas for Step 12 modular dense 3D reconstruction (MVS)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .pointcloud import BoundingBoxStats

DenseEngineId = Literal["colmap_mvs", "openmvs"]
DenseJobStatus = Literal[
    "queued",
    "validating",
    "undistorting",
    "depth_estimation",
    "fusion",
    "evaluating",
    "completed",
    "failed",
]


class DenseEngineCapability(BaseModel):
    """Availability, CUDA/CPU support, and stage-by-stage capability of an MVS engine."""

    engine_id: DenseEngineId
    display_name: str
    available: bool
    can_run_dense: bool
    version: str | None = None
    cuda_built: bool = False
    cpu_capable: bool = False
    requires_gpu: bool = False
    supports_undistortion: bool = False
    supports_depth_estimation: bool = False
    supports_fusion: bool = False
    detail: str
    limitations: list[str] = Field(default_factory=list)
    installation_requirements: list[str] = Field(default_factory=list)


class DenseEnginesStatusResponse(BaseModel):
    """Compatibility summary across all modular dense MVS engines."""

    recommended_engine: DenseEngineId | None = None
    engines: list[DenseEngineCapability] = Field(default_factory=list)


class DenseReconstructionOptions(BaseModel):
    """Algorithm and quality-gate parameters for dense MVS reconstruction."""

    engine: DenseEngineId = Field(
        default="colmap_mvs",
        description="Dense MVS engine identifier ('colmap_mvs' or 'openmvs').",
    )
    max_image_size: int = Field(
        default=1600,
        ge=256,
        le=4096,
        description="Longest image edge during undistortion and patch-match stereo.",
    )
    window_radius: int = Field(default=5, ge=1, le=15)
    num_samples: int = Field(default=15, ge=5, le=50)
    fusion_min_num_pixels: int = Field(default=5, ge=2, le=50)
    fusion_max_reproj_error: float = Field(default=2.0, gt=0.0, le=20.0)
    fusion_max_depth_error: float = Field(default=0.01, gt=0.0, le=1.0)
    min_registered_cameras: int = Field(
        default=4,
        ge=2,
        le=200,
        description="Minimum registered sparse cameras required before attempting MVS.",
    )
    min_sparse_points: int = Field(
        default=100,
        ge=10,
        le=500000,
        description="Minimum sparse 3D points required before attempting MVS.",
    )


class DenseReconstructionCreateRequest(BaseModel):
    """Request payload to queue dense MVS reconstruction from a completed sparse job."""

    source_reconstruction_job_id: UUID = Field(
        ...,
        description="Completed sparse SfM reconstruction job UUID supplying camera poses and calibration.",
    )
    options: DenseReconstructionOptions = Field(default_factory=DenseReconstructionOptions)


class SparseReadinessAssessment(BaseModel):
    """Diagnostic suitability check of a completed sparse SfM model prior to MVS."""

    project_id: UUID
    source_reconstruction_job_id: UUID
    suitable_for_dense: bool
    input_photographs: int = Field(..., ge=0)
    registered_cameras: int = Field(..., ge=0)
    rejected_or_unregistered_photographs: int = Field(..., ge=0)
    sparse_point_count: int = Field(..., ge=0)
    registration_ratio: float = Field(..., ge=0.0, le=1.0)
    coordinate_frame: str = "sfm_arbitrary_scale"
    warnings: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)


class DenseQualityReport(BaseModel):
    """Provenance, coordinate preservation, and geometric metrics for dense MVS output."""

    input_photographs: int = Field(..., ge=0)
    registered_cameras: int = Field(..., ge=0)
    rejected_or_unregistered_photographs: int = Field(..., ge=0)
    dense_point_count: int = Field(..., ge=0)
    has_colors: bool = False
    has_normals: bool = False
    bounding_box: BoundingBoxStats | None = None
    coordinate_frame: str = "sfm_arbitrary_scale"
    scale_calibrated: bool = False
    scale_modified: bool = False
    engine_id: DenseEngineId
    engine_version: str | None = None
    algorithm_parameters: dict = Field(default_factory=dict)
    processing_duration_seconds: float | None = Field(default=None, ge=0.0)
    warnings: list[str] = Field(default_factory=list)


class DenseReconstructionJobResponse(BaseModel):
    """Persistent dense MVS job state, progress stage, and output metadata."""

    job_id: UUID
    project_id: UUID
    source_reconstruction_job_id: UUID
    engine: DenseEngineId
    status: DenseJobStatus
    stage: str
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    options: DenseReconstructionOptions
    quality_report: DenseQualityReport | None = None
    workspace_relative_path: str
    output_ply_relative_path: str | None = None
    error_message: str | None = None


class DenseReconstructionJobListResponse(BaseModel):
    """List of dense MVS jobs for a project."""

    project_id: UUID
    total: int = Field(default=0, ge=0)
    jobs: list[DenseReconstructionJobResponse] = Field(default_factory=list)
