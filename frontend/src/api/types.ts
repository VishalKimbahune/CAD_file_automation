export type ReconstructionEngineType = "colmap" | "vggt" | "pi3";
export type ReconstructionStatus =
  | "queued"
  | "preparing"
  | "feature_extraction"
  | "feature_matching"
  | "sparse_reconstruction"
  | "completed"
  | "failed";

export interface HealthResponse {
  status: string;
  version: string;
  environment: string;
}

export interface SystemInfoResponse {
  application: string;
  version: string;
  environment: string;
  python_version: string;
  platform: string;
}

export interface ColmapStatusResponse {
  available: boolean;
  executable: string;
  version: string | null;
  gpu_enabled: boolean;
  detail: string;
}

export interface EngineCapabilitiesResponse {
  engine_id: string;
  engine_kind: "traditional_sfm" | "ai_reconstruction" | "ai_segmentation";
  enabled: boolean;
  implemented: boolean;
  available: boolean;
  requires_gpu: boolean;
  estimated_vram_gb: number;
  license_review_required: boolean;
  license_note: string;
  detail: string;
}

export interface HybridEnginesStatusResponse {
  default_engine: ReconstructionEngineType;
  gpu_vram_budget_gb: number;
  allow_concurrent_gpu_models: boolean;
  postprocessing_backend: "open3d";
  fusion_policy: string;
  engines: EngineCapabilitiesResponse[];
  segmentation: EngineCapabilitiesResponse;
}

export interface MeshAlgorithmInfo {
  algorithm: "poisson" | "ball_pivoting" | "alpha_shape";
  extrapolates_gaps: boolean;
  requires_normals: boolean;
  description: string;
}

export interface ProjectCreateRequest {
  name?: string;
  description?: string;
}

export interface ProjectResponse {
  project_id: string;
  name: string;
  description: string | null;
  created_at: string;
  image_count: number;
  video_count: number;
  total_files: number;
}

export interface ProjectListResponse {
  projects: ProjectResponse[];
  total: number;
}

export interface UploadMetadataResponse {
  file_id: string;
  project_id: string;
  original_filename: string;
  stored_filename: string;
  media_type: "image" | "video";
  content_type: string;
  file_size: number;
  uploaded_at: string;
}

export interface UploadBatchResponse {
  project_id: string;
  uploaded_count: number;
  files: UploadMetadataResponse[];
}

export interface UploadListResponse {
  project_id: string;
  total: number;
  files: UploadMetadataResponse[];
}

export interface DeleteUploadResponse {
  project_id: string;
  file_id: string;
  deleted: boolean;
  message: string;
}

export interface ReconstructionJobResponse {
  job_id: string;
  project_id: string;
  engine: ReconstructionEngineType;
  engine_kind: "traditional_sfm" | "ai_reconstruction";
  status: ReconstructionStatus;
  stage: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  input_image_count: number;
  extracted_video_frame_count: number;
  prepared_image_count: number;
  workspace_relative_path: string;
  sparse_output_relative_path: string | null;
  error_message: string | null;
}

export interface ReconstructionJobListResponse {
  project_id: string;
  total: number;
  jobs: ReconstructionJobResponse[];
}

export interface ReconstructionResultResponse {
  job_id: string;
  project_id: string;
  engine: ReconstructionEngineType;
  engine_kind: "traditional_sfm" | "ai_reconstruction";
  output_representation: "sparse_point_cloud" | "dense_point_cloud" | "mesh";
  coordinate_frame: string;
  scale_calibrated: boolean;
  alignment_required_for_fusion: boolean;
  postprocessing_target: "open3d";
  status: "completed";
  model_name: string;
  format: "binary" | "text" | "ply";
  num_cameras: number;
  num_registered_images: number;
  num_sparse_points: number;
  sparse_model_relative_path: string;
  files_present: string[];
  note: string;
}

export interface BoundingBoxStats {
  min_bound: number[];
  max_bound: number[];
  extent: number[];
  center: number[];
}

export interface PointCloudStats {
  point_count: number;
  has_normals: boolean;
  has_colors: boolean;
  bounding_box: BoundingBoxStats;
}

export interface PointCloudJobResponse {
  job_id: string;
  project_id: string;
  status: "queued" | "processing" | "completed" | "failed";
  stage: string;
  original_filename: string;
  input_format: "ply" | "pcd" | "xyz";
  input_file_size: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  input_stats: PointCloudStats | null;
  output_stats: PointCloudStats | null;
  removed_outliers_count: number;
  downsampled_points_removed: number;
  normals_estimated: boolean;
  normals_oriented: boolean;
  workspace_relative_path: string;
  output_relative_path: string | null;
  error_message: string | null;
}

export interface PointCloudJobListResponse {
  project_id: string;
  total: number;
  jobs: PointCloudJobResponse[];
}

export interface MeshJobResponse {
  job_id: string;
  project_id: string;
  status: "queued" | "processing" | "completed" | "failed";
  stage: string;
  algorithm: "poisson" | "ball_pivoting" | "alpha_shape";
  source_pointcloud_job_id: string | null;
  source_filename: string;
  source_format: "ply" | "pcd" | "xyz";
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  raw_mesh_vertex_count: number | null;
  raw_mesh_triangle_count: number | null;
  quality_report: {
    vertex_count: number;
    triangle_count: number;
    is_watertight: boolean;
    is_edge_manifold: boolean;
    boundary_loop_count: number;
    surface_area: number;
    volume: number | null;
    bounding_box: BoundingBoxStats;
    deviation_from_input: {
      rms_distance: number;
      max_distance: number;
    };
  } | null;
  geometry_profile: {
    recommended_cad_strategy: string;
    confidence_score: number;
    warnings: string[];
  } | null;
  workspace_relative_path: string;
  raw_mesh_relative_path?: string | null;
  optimized_mesh_relative_path: string | null;
  preview_glb_relative_path?: string | null;
  error_message: string | null;
}

export interface MeshJobListResponse {
  project_id: string;
  total: number;
  jobs: MeshJobResponse[];
}

export type CoordinateUnit = "unknown" | "millimeter" | "meter" | "inch";
export type EvidenceClassification = "measured" | "inferred" | "unknown";
export type GeometryOrigin = "measured" | "reconstructed" | "inferred" | "unknown";
export type ObjectGeometryClassification =
  | "mechanical_prismatic"
  | "rotational"
  | "organic_freeform"
  | "mixed_mechanical_and_freeform"
  | "irregular_or_insufficient";

export interface FeatureRecognitionOptions {
  source_mesh_variant?: "optimized" | "raw";
  units?: CoordinateUnit;
  plane_distance_threshold?: number | null;
  cylinder_distance_threshold?: number | null;
  min_region_area_ratio?: number;
  max_planes?: number;
  max_cylinders?: number;
  detect_symmetry?: boolean;
}

export interface FeatureRecognitionRequest {
  mesh_job_id: string;
  options?: FeatureRecognitionOptions;
}

export interface FeatureRecognitionJobResponse {
  job_id: string;
  project_id: string;
  mesh_job_id: string;
  status: "queued" | "processing" | "completed" | "failed";
  stage: string;
  source_mesh_variant: "optimized" | "raw";
  units: CoordinateUnit;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  options: Required<
    Pick<
      FeatureRecognitionOptions,
      "source_mesh_variant" | "units" | "min_region_area_ratio" | "max_planes" | "max_cylinders" | "detect_symmetry"
    >
  > & {
    plane_distance_threshold: number | null;
    cylinder_distance_threshold: number | null;
  };
  feature_count: number;
  region_count: number;
  geometry_classification: ObjectGeometryClassification | null;
  overall_cad_readiness: string | null;
  confidence_score: number | null;
  workspace_relative_path: string;
  report_relative_path: string | null;
  segmentation_relative_path: string | null;
  error_message: string | null;
}

export interface FeatureRecognitionJobListResponse {
  project_id: string;
  total: number;
  jobs: FeatureRecognitionJobResponse[];
}

export interface DetectedFeature {
  feature_id: string;
  feature_type: string;
  evidence_classification: EvidenceClassification;
  geometry_origin: GeometryOrigin;
  units: CoordinateUnit;
  position: number[];
  orientation: number[];
  dimensions: Record<string, number | null>;
  parameters: Record<string, unknown>;
  detection_method: string;
  fitting_error: number;
  max_error: number;
  confidence_score: number;
  region_id: string;
  supporting_face_count: number;
  supporting_vertex_count: number;
  warnings: string[];
}

export interface PlaneRelationship {
  feature_id_a: string;
  feature_id_b: string;
  relationship: "parallel" | "coplanar" | "perpendicular" | "angled";
  angle_degrees: number;
  distance: number | null;
}

export interface MeshRegionSegment {
  region_id: string;
  region_kind: "planar" | "cylindrical" | "curved" | "irregular" | "uncertain";
  evidence_classification: EvidenceClassification;
  assigned_feature_id: string | null;
  face_count: number;
  vertex_count: number;
  surface_area: number;
  bounding_box: BoundingBoxStats;
  mean_surface_variation: number;
  sharp_boundary_ratio: number;
  neighbor_region_ids: string[];
  uncertain: boolean;
  notes: string[];
}

export interface SurfaceCharacteristicsSummary {
  total_vertices: number;
  total_faces: number;
  total_surface_area: number;
  mean_surface_variation: number;
  max_surface_variation: number;
  sharp_edge_count: number;
  sharp_edge_ratio: number;
  planar_area_ratio: number;
  cylindrical_area_ratio: number;
  spherical_area_ratio: number;
  curved_area_ratio: number;
  irregular_area_ratio: number;
  is_watertight: boolean;
  boundary_loop_count: number;
}

export interface SymmetryFinding {
  symmetry_type: "bilateral" | "rotational" | "repeated_features" | "none_detected";
  evidence_classification: EvidenceClassification;
  axis_or_normal: number[] | null;
  center_point: number[] | null;
  order: number | null;
  matched_feature_ids: string[];
  symmetry_error: number | null;
  confidence_score: number;
  limitations: string[];
}

export interface FeatureProvenance {
  project_id: string;
  mesh_job_id: string;
  source_mesh_variant: "optimized" | "raw";
  source_mesh_relative_path: string;
  mesh_algorithm: string;
  source_pointcloud_job_id: string | null;
  source_filename: string | null;
  reconstruction_job_ids: string[];
  mesh_provenance_notes: string[];
}

export interface CoordinateSystemInfo {
  frame_name: string;
  units: CoordinateUnit;
  axes_preserved: boolean;
  scale_modified: boolean;
  units_note: string;
}

export interface FeatureRecognitionReportResponse {
  job_id: string;
  project_id: string;
  mesh_job_id: string;
  status: "completed";
  source_mesh_variant: "optimized" | "raw";
  source_mesh_relative_path: string;
  units: CoordinateUnit;
  coordinate_system_preserved: boolean;
  coordinate_system: CoordinateSystemInfo;
  source_mesh_modified: boolean;
  geometry_classification: ObjectGeometryClassification;
  bounding_box: BoundingBoxStats;
  resolved_thresholds: Record<string, number>;
  processing_metadata: Record<string, unknown>;
  provenance: FeatureProvenance | null;
  mesh_quality_warnings: string[];
  surface_characteristics: SurfaceCharacteristicsSummary;
  features: DetectedFeature[];
  plane_relationships: PlaneRelationship[];
  regions: MeshRegionSegment[];
  symmetry_findings: SymmetryFinding[];
  cad_readiness: {
    overall_readiness: string;
    confidence_score: number;
    units: CoordinateUnit;
    parametric_primitives_feasible: boolean;
    extrusions_and_revolutions_feasible: boolean;
    holes_and_slots_feasible: boolean;
    hybrid_cad_feasible: boolean;
    freeform_nurbs_feasible: boolean;
    mesh_fallback_recommended: boolean;
    recommended_operations: Array<Record<string, unknown>>;
    limitations: string[];
  };
  segmentation_relative_path: string;
}

export type DisplayMode = "shaded" | "wireframe" | "points";

export type ArtifactKind =
  | "sparse_point_cloud"
  | "dense_point_cloud"
  | "processed_point_cloud"
  | "raw_mesh"
  | "optimized_mesh"
  | "glb_preview"
  | "stl_mesh";

export type DenseEngineId = "colmap_mvs" | "openmvs";
export type DenseJobStatus =
  | "queued"
  | "validating"
  | "undistorting"
  | "depth_estimation"
  | "fusion"
  | "evaluating"
  | "completed"
  | "failed";

export interface DenseEngineCapability {
  engine_id: DenseEngineId;
  display_name: string;
  available: boolean;
  can_run_dense: boolean;
  version: string | null;
  cuda_built: boolean;
  cpu_capable: boolean;
  requires_gpu: boolean;
  supports_undistortion: boolean;
  supports_depth_estimation: boolean;
  supports_fusion: boolean;
  detail: string;
  limitations: string[];
  installation_requirements: string[];
}

export interface DenseEnginesStatusResponse {
  recommended_engine: DenseEngineId | null;
  engines: DenseEngineCapability[];
}

export interface DenseReconstructionOptions {
  engine?: DenseEngineId;
  max_image_size?: number;
  window_radius?: number;
  num_samples?: number;
  fusion_min_num_pixels?: number;
  fusion_max_reproj_error?: number;
  fusion_max_depth_error?: number;
  min_registered_cameras?: number;
  min_sparse_points?: number;
}

export interface DenseReconstructionCreateRequest {
  source_reconstruction_job_id: string;
  options?: DenseReconstructionOptions;
}

export interface SparseReadinessAssessment {
  project_id: string;
  source_reconstruction_job_id: string;
  suitable_for_dense: boolean;
  input_photographs: number;
  registered_cameras: number;
  rejected_or_unregistered_photographs: number;
  sparse_point_count: number;
  registration_ratio: number;
  coordinate_frame: string;
  warnings: string[];
  blocking_reasons: string[];
  recommendations: string[];
}

export interface DenseQualityReport {
  input_photographs: number;
  registered_cameras: number;
  rejected_or_unregistered_photographs: number;
  dense_point_count: number;
  has_colors: boolean;
  has_normals: boolean;
  bounding_box: BoundingBoxStats | null;
  coordinate_frame: string;
  scale_calibrated: boolean;
  scale_modified: boolean;
  engine_id: DenseEngineId;
  engine_version: string | null;
  algorithm_parameters: Record<string, unknown>;
  processing_duration_seconds: number | null;
  warnings: string[];
}

export interface DenseReconstructionJobResponse {
  job_id: string;
  project_id: string;
  source_reconstruction_job_id: string;
  engine: DenseEngineId;
  status: DenseJobStatus;
  stage: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  options: Required<DenseReconstructionOptions>;
  quality_report: DenseQualityReport | null;
  workspace_relative_path: string;
  output_ply_relative_path: string | null;
  error_message: string | null;
}

export interface DenseReconstructionJobListResponse {
  project_id: string;
  total: number;
  jobs: DenseReconstructionJobResponse[];
}

export type PipelineStageStatus =
  | "not_started"
  | "processing"
  | "completed"
  | "failed"
  | "artifact_unavailable";

export interface ReconstructionInputsSummary {
  project_id: string;
  job_id: string;
  input_file_ids: string[];
  registered_file_ids: string[];
  registered_image_names: string[];
}

export interface ViewerArtifactDescriptor {
  id: string;
  stageNumber: number;
  stageLabel: string;
  kind: ArtifactKind;
  format: "ply" | "glb" | "stl";
  label: string;
  jobId: string;
  downloadUrl: string;
  pointCount?: number | null;
  triangleCount?: number | null;
  boundingBox?: BoundingBoxStats | null;
  coordinateFrame?: string;
  scaleCalibrated?: boolean;
  metadataSummary: Record<string, string | number | boolean | null | undefined>;
}

export interface LoadedGeometryStats {
  vertexCount: number;
  faceCount: number;
  hasVertexColors: boolean;
  isPointCloud: boolean;
  boundingBox: BoundingBoxStats;
  format: string;
}

export interface PreparedImageItem {
  filename: string;
  kind: "prepared_photo" | "video_frame";
  file_size: number;
  width?: number | null;
  height?: number | null;
  blur_score?: number | null;
  timestamp_ms?: number | null;
  source_frame_index?: number | null;
  source_filename?: string | null;
}

export interface VideoDiagnosticSummary {
  source_filename: string;
  decoded_ok: boolean;
  codec: string | null;
  width: number;
  height: number;
  orientation: string | null;
  fps_header: number;
  duration_seconds: number;
  decoded_frames: number;
  is_variable_frame_rate: boolean;
  extracted_count: number;
  rejected_blur_count: number;
  rejected_duplicate_count: number;
  error: string | null;
}

export interface SceneClassificationSummary {
  category:
    | "mechanical_object"
    | "household_object"
    | "furniture"
    | "irregular_object"
    | "indoor_room"
    | "unknown_scene";
  recommended_sfm_profile: string;
  recommended_mesh_algorithm: string;
  confidence: number;
  evidence_reasons: string[];
  architectural_line_score: number;
}

export interface ReconstructionMediaAnalysisResponse {
  project_id: string;
  job_id: string;
  prepared_media: {
    input_image_count: number;
    prepared_image_count: number;
    input_video_count: number;
    extracted_video_frame_count: number;
    single_camera_eligible: boolean;
    video_diagnostics: VideoDiagnosticSummary[];
  } | null;
  scene_classification: SceneClassificationSummary | null;
}

export interface ArchitecturalRoomReport {
  project_id: string;
  reconstruction_job_id: string;
  created_at: string;
  scene_type: string;
  data_basis: string;
  scale_calibrated: boolean;
  units: string;
  room_bounds: {
    extent_x: number;
    extent_y: number;
    extent_z_height: number;
    total_points_analyzed: number;
  } | null;
  floor: {
    evidence_classification: string;
    elevation_z: number;
    extent_uv: number[];
    supporting_points: number;
  } | null;
  ceiling: {
    evidence_classification: string;
    elevation_z: number;
    extent_uv: number[];
    supporting_points: number;
  } | null;
  walls: Array<{
    wall_id: string;
    evidence_classification: string;
    normal_xy: number[];
    center: number[];
    length: number;
    height: number;
    supporting_points: number;
  }>;
  openings: Array<{
    wall_id: string;
    opening_type: string;
    evidence_classification: string;
    center_u_fraction: number;
    height_band_fraction: number[];
    confidence: number;
    note: string;
  }>;
  furniture_or_fixture_clusters: Array<{
    cluster_id: string;
    classification: string;
    evidence_classification: string;
    center: number[];
    extent: number[];
    point_count: number;
  }>;
  warnings: string[];
}

export interface PreparedImagesListResponse {
  project_id: string;
  job_id: string;
  count: number;
  images: PreparedImageItem[];
}

export interface ReconstructionLogStage {
  stage: string;
  line_count: number;
  tail: string;
}

export interface ReconstructionLogsResponse {
  project_id: string;
  job_id: string;
  stages: ReconstructionLogStage[];
}
