"""Pydantic schemas for COLMAP availability, hybrid engines, and reconstruction jobs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ReconstructionEngineType = Literal["colmap", "vggt", "pi3"]
ReconstructionEngineKind = Literal["traditional_sfm", "ai_reconstruction"]
OutputRepresentation = Literal["sparse_point_cloud", "dense_point_cloud", "mesh"]
ReconstructionStatus = Literal[
    "queued",
    "preparing",
    "feature_extraction",
    "feature_matching",
    "sparse_reconstruction",
    "completed",
    "failed",
]


class ColmapStatusResponse(BaseModel):
    """COLMAP executable availability and version metadata."""

    available: bool = Field(..., description="Whether COLMAP executable is accessible")
    executable: str = Field(..., description="Configured executable name without server paths")
    version: str | None = Field(default=None, description="Detected COLMAP version if available")
    gpu_enabled: bool = Field(..., description="Whether GPU acceleration is enabled")
    detail: str = Field(..., description="Human-readable status summary")


class EngineCapabilitiesResponse(BaseModel):
    """Availability and readiness summary for a reconstruction or segmentation adapter."""

    engine_id: str
    engine_kind: Literal["traditional_sfm", "ai_reconstruction", "ai_segmentation"]
    enabled: bool
    implemented: bool
    available: bool
    requires_gpu: bool
    estimated_vram_gb: float = Field(default=0.0, ge=0.0)
    license_review_required: bool = True
    license_note: str
    detail: str


class HybridEnginesStatusResponse(BaseModel):
    """Overview of primary COLMAP engine, optional AI engines, and VRAM policy."""

    default_engine: ReconstructionEngineType
    gpu_vram_budget_gb: float
    allow_concurrent_gpu_models: bool
    postprocessing_backend: Literal["open3d"] = "open3d"
    fusion_policy: str
    engines: list[EngineCapabilitiesResponse]
    segmentation: EngineCapabilitiesResponse


class ReconstructionCreateRequest(BaseModel):
    """Optional parameters for launching a reconstruction job."""

    engine: ReconstructionEngineType | None = Field(
        default=None,
        description="Reconstruction engine to use; defaults to configured primary engine (colmap).",
    )


class ReconstructionSummary(BaseModel):
    """Common summary statistics parsed from a validated reconstruction output."""

    engine: ReconstructionEngineType = "colmap"
    engine_kind: ReconstructionEngineKind = "traditional_sfm"
    output_representation: OutputRepresentation = "sparse_point_cloud"
    coordinate_frame: str = "sfm_arbitrary_scale"
    scale_calibrated: bool = False
    model_name: str = Field(..., description="Selected submodel directory name")
    format: Literal["binary", "text", "ply"] = Field(..., description="Output model format")
    num_cameras: int = Field(..., ge=0)
    num_registered_images: int = Field(..., ge=0)
    num_sparse_points: int = Field(..., ge=0)
    sparse_model_relative_path: str = Field(
        ...,
        description="Relative path to sparse model directory inside workspace",
    )
    files_present: list[str] = Field(default_factory=list)


class ReconstructionJobResponse(BaseModel):
    """Persistent reconstruction job status and progress payload."""

    job_id: UUID
    project_id: UUID
    engine: ReconstructionEngineType = "colmap"
    engine_kind: ReconstructionEngineKind = "traditional_sfm"
    status: ReconstructionStatus
    stage: str
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    input_image_count: int = Field(default=0, ge=0)
    extracted_video_frame_count: int = Field(default=0, ge=0)
    prepared_image_count: int = Field(default=0, ge=0)
    workspace_relative_path: str
    sparse_output_relative_path: str | None = None
    error_message: str | None = None


class ReconstructionJobListResponse(BaseModel):
    """List of reconstruction jobs belonging to a project."""

    project_id: UUID
    total: int = Field(default=0, ge=0)
    jobs: list[ReconstructionJobResponse] = Field(default_factory=list)


class ReconstructionResultResponse(BaseModel):
    """Validated common reconstruction result returned for a completed job."""

    job_id: UUID
    project_id: UUID
    engine: ReconstructionEngineType = "colmap"
    engine_kind: ReconstructionEngineKind = "traditional_sfm"
    output_representation: OutputRepresentation = "sparse_point_cloud"
    coordinate_frame: str = "sfm_arbitrary_scale"
    scale_calibrated: bool = False
    alignment_required_for_fusion: bool = True
    postprocessing_target: Literal["open3d"] = "open3d"
    status: Literal["completed"]
    model_name: str
    format: Literal["binary", "text", "ply"]
    num_cameras: int = Field(..., ge=0)
    num_registered_images: int = Field(..., ge=0)
    num_sparse_points: int = Field(..., ge=0)
    sparse_model_relative_path: str
    files_present: list[str] = Field(default_factory=list)
    note: str = Field(
        default=(
            "Traditional COLMAP sparse SfM point cloud with arbitrary scale; "
            "requires alignment, scale normalization, and compatibility checks before "
            "fusion with AI reconstruction outputs, and is not a CAD model."
        )
    )
