"""Pydantic schemas for Open3D point-cloud processing endpoints."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

PointCloudFormat = Literal["ply", "pcd", "xyz"]
PointCloudJobStatus = Literal["queued", "processing", "completed", "failed"]


class PointCloudProcessingOptions(BaseModel):
    """Configurable Open3D point-cloud filtering and normal-estimation parameters."""

    voxel_size: float | None = Field(
        default=0.01,
        gt=0.0,
        le=100.0,
        description="Voxel grid size for downsampling; set null to skip downsampling.",
    )
    enable_statistical_outlier_removal: bool = Field(
        default=True,
        description="Whether to run statistical outlier removal.",
    )
    stat_nb_neighbors: int = Field(
        default=20,
        ge=1,
        le=500,
        description="Number of nearest neighbors used for statistical outlier removal.",
    )
    stat_std_ratio: float = Field(
        default=2.0,
        gt=0.0,
        le=50.0,
        description="Standard deviation multiplier threshold for statistical outlier removal.",
    )
    enable_radius_outlier_removal: bool = Field(
        default=False,
        description="Whether to run radius outlier removal.",
    )
    radius_nb_points: int = Field(
        default=8,
        ge=1,
        le=500,
        description="Minimum neighbors within radius required to keep a point.",
    )
    radius: float = Field(
        default=0.05,
        gt=0.0,
        le=100.0,
        description="Search radius for radius outlier removal.",
    )
    estimate_normals: bool = Field(
        default=True,
        description="Whether to estimate point normals.",
    )
    normal_radius: float = Field(
        default=0.1,
        gt=0.0,
        le=100.0,
        description="Neighborhood search radius for normal estimation.",
    )
    normal_max_nn: int = Field(
        default=30,
        ge=3,
        le=500,
        description="Maximum neighbors used during normal estimation.",
    )
    orient_normals: bool = Field(
        default=True,
        description="Whether to orient estimated normals consistently.",
    )
    normal_orientation_k: int = Field(
        default=10,
        ge=3,
        le=100,
        description="k-nearest neighbors for consistent tangent-plane normal orientation.",
    )


class BoundingBoxStats(BaseModel):
    """Axis-aligned bounding box metrics for a point cloud."""

    min_bound: list[float] = Field(..., min_length=3, max_length=3)
    max_bound: list[float] = Field(..., min_length=3, max_length=3)
    extent: list[float] = Field(..., min_length=3, max_length=3)
    center: list[float] = Field(..., min_length=3, max_length=3)


class PointCloudStats(BaseModel):
    """Geometric summary statistics for an input or processed point cloud."""

    point_count: int = Field(..., ge=0)
    has_normals: bool
    has_colors: bool
    bounding_box: BoundingBoxStats


class PointCloudJobResponse(BaseModel):
    """Persistent Open3D point-cloud processing job status and statistics."""

    job_id: UUID
    project_id: UUID
    status: PointCloudJobStatus
    stage: str
    original_filename: str
    input_format: PointCloudFormat
    input_file_size: int = Field(..., ge=1)
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    parameters: PointCloudProcessingOptions
    input_stats: PointCloudStats | None = None
    output_stats: PointCloudStats | None = None
    removed_outliers_count: int = Field(default=0, ge=0)
    downsampled_points_removed: int = Field(default=0, ge=0)
    normals_estimated: bool = False
    normals_oriented: bool = False
    workspace_relative_path: str
    output_relative_path: str | None = None
    error_message: str | None = None


class PointCloudJobListResponse(BaseModel):
    """List of point-cloud processing jobs for a project."""

    project_id: UUID
    total: int = Field(default=0, ge=0)
    jobs: list[PointCloudJobResponse] = Field(default_factory=list)


class PointCloudOutputMetadataResponse(BaseModel):
    """Metadata and geometry statistics for a completed processed PLY point cloud."""

    job_id: UUID
    project_id: UUID
    status: Literal["completed"] = "completed"
    original_filename: str
    input_format: PointCloudFormat
    input_file_size: int = Field(..., ge=1)
    output_filename: str = "processed.ply"
    output_format: Literal["ply"] = "ply"
    output_file_size: int = Field(..., ge=1)
    output_relative_path: str
    input_stats: PointCloudStats
    output_stats: PointCloudStats
    removed_outliers_count: int = Field(..., ge=0)
    downsampled_points_removed: int = Field(..., ge=0)
    normals_estimated: bool
    normals_oriented: bool
    parameters: PointCloudProcessingOptions
