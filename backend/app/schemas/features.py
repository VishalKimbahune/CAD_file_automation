"""Pydantic schemas for general-purpose geometric understanding and feature recognition."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .pointcloud import BoundingBoxStats

EvidenceClassification = Literal["measured", "inferred", "unknown"]
GeometryOrigin = Literal["measured", "reconstructed", "inferred", "unknown"]
CoordinateUnit = Literal["unknown", "millimeter", "meter", "inch"]
FeatureJobStatus = Literal["queued", "processing", "completed", "failed"]
FeatureType = Literal[
    "plane",
    "cylinder",
    "sphere",
    "circular_hole",
    "circular_opening",
    "slot_or_groove",
    "boss_or_shaft_section",
    "curved_surface",
    "irregular_region",
]
RegionKind = Literal["planar", "cylindrical", "curved", "irregular", "uncertain"]
ObjectGeometryClassification = Literal[
    "mechanical_prismatic",
    "rotational",
    "organic_freeform",
    "mixed_mechanical_and_freeform",
    "irregular_or_insufficient",
]
CadReadinessLevel = Literal[
    "ready_parametric",
    "ready_hybrid",
    "ready_freeform_nurbs",
    "mesh_fallback_only",
]


class FeatureRecognitionOptions(BaseModel):
    """Configurable parameters for geometric feature recognition and segmentation."""

    source_mesh_variant: Literal["optimized", "raw"] = Field(
        default="optimized",
        description="Which preserved mesh artifact from Step 8 to analyze read-only.",
    )
    units: CoordinateUnit = Field(
        default="unknown",
        description="Known coordinate units if calibrated; defaults to 'unknown' (never assumed).",
    )
    plane_distance_threshold: float | None = Field(
        default=None,
        gt=0.0,
        le=100.0,
        description="Optional RANSAC plane distance threshold; auto-scaled from mesh edge length when null.",
    )
    cylinder_distance_threshold: float | None = Field(
        default=None,
        gt=0.0,
        le=100.0,
        description="Optional cylinder radial residual threshold; auto-scaled when null.",
    )
    min_region_area_ratio: float = Field(
        default=0.015,
        gt=0.0,
        lt=0.5,
        description="Minimum fraction of total mesh surface area for primary feature detection.",
    )
    max_planes: int = Field(default=24, ge=1, le=100)
    max_cylinders: int = Field(default=16, ge=1, le=100)
    detect_symmetry: bool = Field(default=True)


class FeatureRecognitionRequest(BaseModel):
    """Request payload for starting feature recognition on a completed Step 8 mesh job."""

    mesh_job_id: UUID = Field(..., description="Completed Step 8 mesh job UUID to analyze.")
    options: FeatureRecognitionOptions = Field(default_factory=FeatureRecognitionOptions)


class DetectedFeature(BaseModel):
    """Structured geometric feature detected from reconstructed mesh geometry."""

    feature_id: UUID
    feature_type: FeatureType
    evidence_classification: EvidenceClassification
    geometry_origin: GeometryOrigin = "reconstructed"
    units: CoordinateUnit = "unknown"
    position: list[float] = Field(..., min_length=3, max_length=3)
    orientation: list[float] = Field(..., min_length=3, max_length=3)
    dimensions: dict[str, float | None] = Field(default_factory=dict)
    parameters: dict = Field(default_factory=dict)
    detection_method: str
    fitting_error: float = Field(..., ge=0.0)
    max_error: float = Field(..., ge=0.0)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    region_id: str
    supporting_face_count: int = Field(..., ge=0)
    supporting_vertex_count: int = Field(..., ge=0)
    warnings: list[str] = Field(default_factory=list)


class PlaneRelationship(BaseModel):
    """Pairwise angular and offset relationship between two detected planar features."""

    feature_id_a: UUID
    feature_id_b: UUID
    relationship: Literal["parallel", "coplanar", "perpendicular", "angled"]
    angle_degrees: float = Field(..., ge=0.0, le=180.0)
    distance: float | None = Field(default=None, ge=0.0)


class MeshRegionSegment(BaseModel):
    """Segmented mesh region linked exclusively to at most one primary geometric feature."""

    region_id: str
    region_kind: RegionKind
    evidence_classification: EvidenceClassification
    assigned_feature_id: UUID | None = None
    face_count: int = Field(..., ge=1)
    vertex_count: int = Field(..., ge=1)
    surface_area: float = Field(..., ge=0.0)
    bounding_box: BoundingBoxStats
    mean_surface_variation: float = Field(..., ge=0.0)
    sharp_boundary_ratio: float = Field(..., ge=0.0, le=1.0)
    neighbor_region_ids: list[str] = Field(default_factory=list)
    face_indices_sample: list[int] = Field(default_factory=list)
    uncertain: bool = False
    notes: list[str] = Field(default_factory=list)


class SurfaceCharacteristicsSummary(BaseModel):
    """Global surface curvature, sharp-edge, and region-type coverage metrics."""

    total_vertices: int = Field(..., ge=0)
    total_faces: int = Field(..., ge=0)
    total_surface_area: float = Field(..., ge=0.0)
    mean_surface_variation: float = Field(..., ge=0.0)
    max_surface_variation: float = Field(..., ge=0.0)
    sharp_edge_count: int = Field(..., ge=0)
    sharp_edge_ratio: float = Field(..., ge=0.0, le=1.0)
    planar_area_ratio: float = Field(..., ge=0.0, le=1.0)
    cylindrical_area_ratio: float = Field(..., ge=0.0, le=1.0)
    spherical_area_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    curved_area_ratio: float = Field(..., ge=0.0, le=1.0)
    irregular_area_ratio: float = Field(..., ge=0.0, le=1.0)
    is_watertight: bool
    boundary_loop_count: int = Field(..., ge=0)


class CoordinateSystemInfo(BaseModel):
    """Explicit coordinate reference frame and unit disclosure."""

    frame_name: str = "source_mesh_coordinate_system"
    units: CoordinateUnit = "unknown"
    axes_preserved: bool = True
    scale_modified: bool = False
    units_note: str = (
        "Units are reported as unknown unless explicitly supplied from calibrated input."
    )


class FeatureProvenance(BaseModel):
    """Lineage linking project, mesh job, point cloud, and reconstruction history."""

    project_id: UUID
    mesh_job_id: UUID
    source_mesh_variant: Literal["optimized", "raw"]
    source_mesh_relative_path: str
    mesh_algorithm: str
    source_pointcloud_job_id: UUID | None = None
    source_filename: str | None = None
    reconstruction_job_ids: list[UUID] = Field(default_factory=list)
    mesh_provenance_notes: list[str] = Field(default_factory=list)


class SymmetryFinding(BaseModel):
    """Candidate rotational, bilateral, or repeated-feature symmetry finding."""

    symmetry_type: Literal["bilateral", "rotational", "repeated_features", "none_detected"]
    evidence_classification: EvidenceClassification
    axis_or_normal: list[float] | None = None
    center_point: list[float] | None = None
    order: int | None = None
    matched_feature_ids: list[UUID] = Field(default_factory=list)
    symmetry_error: float | None = Field(default=None, ge=0.0)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class CadReadinessReport(BaseModel):
    """Structured CAD-readiness assessment guiding future parametric/hybrid/NURBS generation."""

    overall_readiness: CadReadinessLevel
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    units: CoordinateUnit = "unknown"
    parametric_primitives_feasible: bool
    extrusions_and_revolutions_feasible: bool
    holes_and_slots_feasible: bool
    hybrid_cad_feasible: bool
    freeform_nurbs_feasible: bool
    mesh_fallback_recommended: bool
    recommended_operations: list[dict] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class FeatureRecognitionReportResponse(BaseModel):
    """Complete feature recognition, segmentation, symmetry, and CAD-readiness report."""

    job_id: UUID
    project_id: UUID
    mesh_job_id: UUID
    status: Literal["completed"] = "completed"
    source_mesh_variant: Literal["optimized", "raw"]
    source_mesh_relative_path: str
    units: CoordinateUnit = "unknown"
    coordinate_system_preserved: bool = True
    coordinate_system: CoordinateSystemInfo = Field(default_factory=CoordinateSystemInfo)
    source_mesh_modified: bool = False
    geometry_classification: ObjectGeometryClassification = "irregular_or_insufficient"
    bounding_box: BoundingBoxStats
    options: FeatureRecognitionOptions
    resolved_thresholds: dict = Field(default_factory=dict)
    processing_metadata: dict = Field(default_factory=dict)
    provenance: FeatureProvenance | None = None
    mesh_quality_warnings: list[str] = Field(default_factory=list)
    surface_characteristics: SurfaceCharacteristicsSummary
    features: list[DetectedFeature] = Field(default_factory=list)
    plane_relationships: list[PlaneRelationship] = Field(default_factory=list)
    regions: list[MeshRegionSegment] = Field(default_factory=list)
    symmetry_findings: list[SymmetryFinding] = Field(default_factory=list)
    cad_readiness: CadReadinessReport
    segmentation_relative_path: str


class FeatureRecognitionJobResponse(BaseModel):
    """Persistent feature recognition job status and high-level summary."""

    job_id: UUID
    project_id: UUID
    mesh_job_id: UUID
    status: FeatureJobStatus
    stage: str
    source_mesh_variant: Literal["optimized", "raw"]
    units: CoordinateUnit = "unknown"
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    options: FeatureRecognitionOptions
    feature_count: int = Field(default=0, ge=0)
    region_count: int = Field(default=0, ge=0)
    geometry_classification: ObjectGeometryClassification | None = None
    overall_cad_readiness: CadReadinessLevel | None = None
    confidence_score: float | None = Field(default=None, ge=0.0, le=1.0)
    workspace_relative_path: str
    report_relative_path: str | None = None
    segmentation_relative_path: str | None = None
    error_message: str | None = None


class FeatureRecognitionJobListResponse(BaseModel):
    """List of feature recognition jobs for a project."""

    project_id: UUID
    total: int = Field(default=0, ge=0)
    jobs: list[FeatureRecognitionJobResponse] = Field(default_factory=list)
