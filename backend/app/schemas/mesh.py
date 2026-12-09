"""Pydantic schemas for general-purpose mesh reconstruction, quality, and CAD strategy routing."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from .pointcloud import BoundingBoxStats, PointCloudFormat

MeshAlgorithm = Literal["poisson", "ball_pivoting", "alpha_shape"]
MeshJobStatus = Literal["queued", "processing", "completed", "failed"]
RecommendedCadStrategy = Literal[
    "parametric_primitives",
    "hybrid_parametric_freeform",
    "freeform_nurbs",
    "mesh_fallback_only",
]


class MeshReconstructionOptions(BaseModel):
    """Configurable parameters for surface reconstruction and feature-preserving cleanup."""

    algorithm: MeshAlgorithm = Field(
        default="poisson",
        description="Surface reconstruction algorithm ('poisson', 'ball_pivoting', 'alpha_shape').",
    )
    poisson_depth: int = Field(
        default=8,
        ge=4,
        le=12,
        description="Octree depth for Screened Poisson reconstruction.",
    )
    poisson_scale: float = Field(
        default=1.1,
        gt=1.0,
        le=2.0,
        description="Bounding ratio between reconstruction cube and point cloud.",
    )
    poisson_density_trim_quantile: float | None = Field(
        default=0.05,
        ge=0.0,
        lt=0.5,
        description="Lower density quantile trimmed to remove extrapolated Poisson skirts; null disables.",
    )
    ball_pivoting_radii: list[float] | None = Field(
        default=None,
        description="Optional explicit ball radii; auto-computed from NN spacing when null.",
    )
    alpha: float | None = Field(
        default=None,
        gt=0.0,
        le=1000.0,
        description="Alpha radius for Alpha Shape reconstruction; auto-computed when null.",
    )
    preserve_sharp_features: bool = Field(
        default=True,
        description="Preserve sharp edges, grooves, holes, and fine features during cleanup.",
    )
    taubin_smooth_iterations: int = Field(
        default=0,
        ge=0,
        le=20,
        description="Optional volume-preserving Taubin smoothing iterations (0 disables smoothing).",
    )
    remove_isolated_small_components: bool = Field(
        default=True,
        description="Remove tiny disconnected speckle components below threshold.",
    )
    min_component_triangle_ratio: float = Field(
        default=0.02,
        ge=0.0,
        lt=0.5,
        description="Minimum triangle fraction relative to largest component to retain.",
    )
    decimation_target_triangles: int | None = Field(
        default=None,
        ge=100,
        description="Optional quadric decimation triangle target; null preserves full detail.",
    )
    export_preview_glb: bool = Field(
        default=True,
        description="Whether to export an additional GLB preview alongside PLY outputs.",
    )

    @field_validator("ball_pivoting_radii")
    @classmethod
    def validate_radii(cls, value: list[float] | None) -> list[float] | None:
        if value is None:
            return None
        if len(value) == 0:
            raise ValueError("ball_pivoting_radii cannot be empty when provided")
        if any(r <= 0.0 for r in value):
            raise ValueError("All ball_pivoting_radii values must be positive")
        return [float(r) for r in value]


class GeometryProvenance(BaseModel):
    """Explicit separation between measured, algorithmically reconstructed, and inferred geometry."""

    measured_source: str = Field(..., description="Origin of measured point coordinates")
    reconstructed_surface: MeshAlgorithm = Field(..., description="Algorithm that generated triangles")
    extrapolated_gap_filling: bool = Field(
        ...,
        description="Whether the chosen mesher extrapolates surfaces across sparse gaps",
    )
    hole_filling_applied: bool = Field(
        default=False,
        description="Whether synthetic hole-filling was run during postprocessing",
    )
    smoothing_applied: bool = Field(
        default=False,
        description="Whether Taubin smoothing modified reconstructed vertex positions",
    )
    decimation_applied: bool = Field(
        default=False,
        description="Whether quadric decimation reduced original triangle count",
    )
    scale_modified: bool = Field(
        default=False,
        description="Always false: dimensional scale is strictly preserved",
    )
    notes: list[str] = Field(default_factory=list)


class MeshDeviationMetrics(BaseModel):
    """Point-to-mesh Euclidean distance metrics against the measured input point cloud."""

    measured_point_count: int = Field(..., ge=1)
    mean_distance: float = Field(..., ge=0.0)
    rms_distance: float = Field(..., ge=0.0)
    percentile_95_distance: float = Field(..., ge=0.0)
    max_distance: float = Field(..., ge=0.0)


class MeshQualityReport(BaseModel):
    """Independently validated topological, dimensional, and accuracy metrics."""

    vertex_count: int = Field(..., ge=0)
    triangle_count: int = Field(..., ge=0)
    is_watertight: bool
    is_winding_consistent: bool
    is_edge_manifold: bool
    is_vertex_manifold: bool
    euler_number: int
    connected_components: int = Field(..., ge=0)
    boundary_edge_count: int = Field(..., ge=0)
    boundary_loop_count: int = Field(..., ge=0)
    surface_area: float = Field(..., ge=0.0)
    volume: float | None = Field(
        default=None,
        description="Enclosed volume; reported only when mesh is validated watertight.",
    )
    bounding_box: BoundingBoxStats
    deviation_from_input: MeshDeviationMetrics


class GeometryProfile(BaseModel):
    """Preliminary geometric surface profile and downstream hybrid CAD strategy recommendation."""

    sharp_edge_ratio: float = Field(..., ge=0.0, le=1.0)
    planar_or_orthogonal_ratio: float = Field(..., ge=0.0, le=1.0)
    smooth_curved_ratio: float = Field(..., ge=0.0, le=1.0)
    supports_hybrid_decomposition: bool
    parametric_candidate_ratio: float = Field(..., ge=0.0, le=1.0)
    freeform_candidate_ratio: float = Field(..., ge=0.0, le=1.0)
    recommended_cad_strategy: RecommendedCadStrategy
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)


class MeshAlgorithmInfo(BaseModel):
    """Verified capabilities of an available mesh reconstruction engine."""

    algorithm: MeshAlgorithm
    extrapolates_gaps: bool
    requires_normals: bool
    description: str


class MeshJobResponse(BaseModel):
    """Persistent mesh reconstruction job status, provenance, and quality metrics."""

    job_id: UUID
    project_id: UUID
    status: MeshJobStatus
    stage: str
    algorithm: MeshAlgorithm
    source_pointcloud_job_id: UUID | None = None
    source_filename: str
    source_format: PointCloudFormat
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    parameters: MeshReconstructionOptions
    algorithm_parameters_used: dict = Field(default_factory=dict)
    raw_mesh_vertex_count: int | None = None
    raw_mesh_triangle_count: int | None = None
    raw_mesh_bounding_box: BoundingBoxStats | None = None
    quality_report: MeshQualityReport | None = None
    geometry_profile: GeometryProfile | None = None
    geometry_provenance: GeometryProvenance | None = None
    workspace_relative_path: str
    raw_mesh_relative_path: str | None = None
    optimized_mesh_relative_path: str | None = None
    preview_glb_relative_path: str | None = None
    error_message: str | None = None


class MeshJobListResponse(BaseModel):
    """List of mesh reconstruction jobs for a project."""

    project_id: UUID
    total: int = Field(default=0, ge=0)
    jobs: list[MeshJobResponse] = Field(default_factory=list)


class MeshOutputMetadataResponse(BaseModel):
    """Validated metadata and geometric reports for a completed mesh reconstruction job."""

    job_id: UUID
    project_id: UUID
    status: Literal["completed"] = "completed"
    algorithm: MeshAlgorithm
    source_pointcloud_job_id: UUID | None = None
    source_filename: str
    raw_mesh_relative_path: str
    raw_mesh_file_size: int = Field(..., ge=1)
    optimized_mesh_relative_path: str
    optimized_mesh_file_size: int = Field(..., ge=1)
    preview_glb_relative_path: str | None = None
    preview_glb_file_size: int | None = None
    algorithm_parameters_used: dict = Field(default_factory=dict)
    raw_mesh_bounding_box: BoundingBoxStats
    quality_report: MeshQualityReport
    geometry_profile: GeometryProfile
    geometry_provenance: GeometryProvenance
    parameters: MeshReconstructionOptions
