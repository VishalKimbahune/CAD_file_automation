import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Download,
  FileCode2,
  FileVideo,
  Image as ImageIcon,
  Layers,
  Maximize2,
  Sliders,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  getArchitecturalRoomReport,
  getPreparedImageUrl,
  getReconstructionMediaAnalysis,
  listPreparedImages,
} from "../api/reconstructions";
import type {
  ArchitecturalRoomReport,
  PreparedImagesListResponse,
  ReconstructionMediaAnalysisResponse,
  UploadMetadataResponse,
} from "../api/types";
import { getUploadFileUrl } from "../api/uploads";
import { Viewport3D } from "../components/workspace/Viewport3D";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatBytes, formatTimestamp } from "../utils/format";

export function ResultsPage() {
  const { projectId } = useParams<{ projectId?: string }>();
  const {
    selectedProject,
    selectProject,
    uploads,
    reconstructions,
    latestReconstructionResult,
    denseReconstructions,
    pointCloudJobs,
    meshJobs,
    featureJobs,
    latestFeatureReport,
    availableArtifacts,
    loadedGeometryStats,
    hybridEngines,
  } = useWorkbench();

  const [preparedImages, setPreparedImages] = useState<PreparedImagesListResponse | null>(null);
  const [mediaAnalysis, setMediaAnalysis] = useState<ReconstructionMediaAnalysisResponse | null>(null);
  const [architecturalReport, setArchitecturalReport] = useState<ArchitecturalRoomReport | null>(null);
  const [inspectedPhoto, setInspectedPhoto] = useState<UploadMetadataResponse | null>(null);
  const [inspectedPreparedFile, setInspectedPreparedFile] = useState<string | null>(null);
  const [stepNoticeOpen, setStepNoticeOpen] = useState(false);

  useEffect(() => {
    if (projectId && selectedProject?.project_id !== projectId) {
      void selectProject(projectId);
    }
  }, [projectId, selectedProject?.project_id, selectProject]);

  const latestRecon = reconstructions[0] ?? null;
  const latestDense = denseReconstructions[0] ?? null;
  const latestPcd = pointCloudJobs[0] ?? null;
  const latestMesh = meshJobs[0] ?? null;
  const latestFeature = featureJobs[0] ?? null;

  useEffect(() => {
    if (!selectedProject || !latestRecon) {
      setPreparedImages(null);
      setMediaAnalysis(null);
      setArchitecturalReport(null);
      return;
    }
    let cancelled = false;
    void listPreparedImages(selectedProject.project_id, latestRecon.job_id)
      .then((res) => {
        if (!cancelled) setPreparedImages(res);
      })
      .catch(() => {
        if (!cancelled) setPreparedImages(null);
      });
    void getReconstructionMediaAnalysis(selectedProject.project_id, latestRecon.job_id)
      .then((res) => {
        if (!cancelled) setMediaAnalysis(res);
      })
      .catch(() => {
        if (!cancelled) setMediaAnalysis(null);
      });
    void getArchitecturalRoomReport(selectedProject.project_id, latestRecon.job_id)
      .then((res) => {
        if (!cancelled) setArchitecturalReport(res);
      })
      .catch(() => {
        if (!cancelled) setArchitecturalReport(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedProject, latestRecon]);

  if (!selectedProject) {
    return (
      <div className="mx-auto max-w-5xl py-10">
        <div className="border border-cad-border bg-cad-panel p-8 text-center text-xs text-cad-muted">
          No project selected. Choose a project from{" "}
          <Link to="/projects" className="text-cad-accent hover:underline">
            My Projects
          </Link>{" "}
          or upload media on{" "}
          <Link to="/" className="text-cad-accent hover:underline">
            Home
          </Link>
          .
        </div>
      </div>
    );
  }

  const imageUploads = uploads.filter((u) => u.media_type === "image");
  const videoUploads = uploads.filter((u) => u.media_type === "video");
  const activeMeshCompleted = meshJobs.find((m) => m.status === "completed") ?? null;

  const isRoomProject =
    mediaAnalysis?.scene_classification?.category === "indoor_room" ||
    Boolean(architecturalReport) ||
    selectedProject.description?.toLowerCase().includes("room") ||
    selectedProject.name.toLowerCase().includes("room");

  const bboxExtent =
    architecturalReport?.room_bounds
      ? [
          architecturalReport.room_bounds.extent_x,
          architecturalReport.room_bounds.extent_y,
          architecturalReport.room_bounds.extent_z_height,
        ]
      : loadedGeometryStats?.boundingBox.extent ??
        activeMeshCompleted?.quality_report?.bounding_box.extent ??
        latestFeatureReport?.bounding_box?.extent ??
        null;

  const scaleCalibrated =
    (latestFeatureReport ? latestFeatureReport.units !== "unknown" : false) ||
    Boolean(architecturalReport?.scale_calibrated) ||
    Boolean(latestReconstructionResult?.scale_calibrated);

  const cadWarnings: string[] = [
    ...(architecturalReport?.warnings ?? []),
    ...(latestFeatureReport?.mesh_quality_warnings ?? []),
    ...(activeMeshCompleted?.geometry_profile?.warnings ?? []),
    ...(latestDense?.quality_report?.warnings ?? []),
  ];

  const measuredCount =
    latestFeatureReport?.features.filter(
      (f) => f.evidence_classification === "measured"
    ).length ?? 0;
  const inferredCount =
    latestFeatureReport?.features.filter(
      (f) => f.evidence_classification === "inferred"
    ).length ?? 0;

  return (
    <div className="mx-auto max-w-6xl space-y-8 py-6">
      {/* Page Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-cad-border pb-4">
        <div>
          <div className="text-xs text-cad-muted">Conversion Results</div>
          <h1 className="mt-0.5 text-xl font-semibold text-cad-text">{selectedProject.name}</h1>
          {selectedProject.description && (
            <p className="mt-0.5 text-xs text-cad-muted">{selectedProject.description}</p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/projects/${selectedProject.project_id}/process`}
            className="border border-cad-border bg-cad-panel px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
          >
            Processing Status
          </Link>
          <Link
            to="/advanced"
            className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-muted hover:bg-cad-elevated hover:text-cad-text"
          >
            <Sliders className="h-3.5 w-3.5" />
            <span>Technical Workspace</span>
          </Link>
        </div>
      </div>

      {/* Section C placed prominently alongside Summary, while keeping explicit labeled A-E order below cleanly */}
      {/* A. Original Input */}
      <section className="space-y-3 border border-cad-border bg-cad-panel p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-cad-text">A. Original Input</h2>
            <p className="text-xs text-cad-muted">
              {imageUploads.length} photograph(s) and {videoUploads.length} video(s) preserved in original quality.
            </p>
          </div>
          <span className="font-mono text-xs text-cad-muted">
            {uploads.length} total file(s)
          </span>
        </div>

        {uploads.length === 0 ? (
          <div className="border border-cad-border bg-cad-surface/40 p-6 text-center text-xs text-cad-muted">
            No files have been uploaded to this project yet.
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 md:grid-cols-6">
            {uploads.map((file) => (
              <div
                key={file.file_id}
                className="group relative border border-cad-border bg-cad-surface p-2"
              >
                <div className="relative mb-1.5 flex h-24 items-center justify-center overflow-hidden bg-cad-bg">
                  {file.media_type === "image" ? (
                    <>
                      <img
                        src={getUploadFileUrl(selectedProject.project_id, file.file_id)}
                        alt={file.original_filename}
                        loading="lazy"
                        onClick={() => setInspectedPhoto(file)}
                        className="h-full w-full cursor-pointer object-cover"
                      />
                      <button
                        type="button"
                        onClick={() => setInspectedPhoto(file)}
                        title="Inspect original photograph"
                        className="absolute right-1 top-1 bg-black/70 p-1 text-white opacity-0 transition-opacity group-hover:opacity-100"
                      >
                        <Maximize2 className="h-3 w-3" />
                      </button>
                    </>
                  ) : (
                    <FileVideo className="h-7 w-7 text-cad-muted" />
                  )}
                </div>
                <div className="truncate text-[11px] text-cad-text" title={file.original_filename}>
                  {file.original_filename}
                </div>
                <div className="mt-0.5 text-[10px] text-cad-muted">
                  {formatBytes(file.file_size)}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* B. Processed Images */}
      <section className="space-y-3 border border-cad-border bg-cad-panel p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-cad-text">B. Processed Images</h2>
            <p className="text-xs text-cad-muted">
              Standardized views and extracted video frames prepared for 3D reconstruction.
            </p>
          </div>
          {preparedImages && (
            <span className="font-mono text-xs text-cad-muted">
              {preparedImages.count} processed frame(s)
            </span>
          )}
        </div>

        {preparedImages && preparedImages.images.length > 0 && latestRecon ? (
          <div className="space-y-3">
            {mediaAnalysis?.prepared_media?.video_diagnostics &&
              mediaAnalysis.prepared_media.video_diagnostics.length > 0 && (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {mediaAnalysis.prepared_media.video_diagnostics.map((vd, idx) => (
                    <div
                      key={idx}
                      className="border border-cad-border bg-cad-surface/60 px-3 py-2 text-[11px] text-cad-muted"
                    >
                      <div className="font-medium text-cad-text">{vd.source_filename}</div>
                      <div className="mt-0.5 font-mono">
                        {vd.width}×{vd.height} · {vd.codec ?? "h264"} · {vd.duration_seconds}s ·{" "}
                        {vd.is_variable_frame_rate ? "VFR" : `${vd.fps_header} fps`} ·{" "}
                        {vd.decoded_frames} decoded → {vd.extracted_count} keyframes
                      </div>
                      <div className="mt-0.5">
                        Filtered: {vd.rejected_blur_count} blurry · {vd.rejected_duplicate_count}{" "}
                        near-duplicate frame(s)
                      </div>
                    </div>
                  ))}
                </div>
              )}

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 md:grid-cols-6">
              {preparedImages.images.map((img) => (
                <div
                  key={img.filename}
                  onClick={() => setInspectedPreparedFile(img.filename)}
                  className="cursor-pointer border border-cad-border bg-cad-surface p-2 hover:border-cad-muted"
                >
                  <div className="mb-1.5 h-24 overflow-hidden bg-cad-bg">
                    <img
                      src={getPreparedImageUrl(
                        selectedProject.project_id,
                        latestRecon.job_id,
                        img.filename,
                        true
                      )}
                      alt={img.filename}
                      loading="lazy"
                      className="h-full w-full object-cover"
                    />
                  </div>
                  <div className="truncate font-mono text-[11px] text-cad-text">{img.filename}</div>
                  <div className="mt-0.5 text-[10px] text-cad-muted">
                    {img.kind === "video_frame"
                      ? img.timestamp_ms != null
                        ? `${(img.timestamp_ms / 1000).toFixed(1)}s frame`
                        : "Video frame"
                      : "Photo"}
                    {img.blur_score != null ? ` · sharp ${Math.round(img.blur_score)}` : ""}
                  </div>
                </div>
              ))}
            </div>
            {!hybridEngines?.segmentation.enabled && (
              <div className="text-xs text-cad-muted">
                Note: Automatic foreground object segmentation (SAM 2) is currently disabled; full prepared keyframes are shown above.
              </div>
            )}
          </div>
        ) : (
          <div className="flex items-center gap-2 border border-cad-border bg-cad-surface/40 p-5 text-xs text-cad-muted">
            <ImageIcon className="h-4 w-4 shrink-0" />
            <span>
              No processed frames generated yet. Prepared views and extracted video frames appear here once processing starts.
            </span>
          </div>
        )}
      </section>

      {/* C. 3D Reconstruction */}
      <section className="space-y-3 border border-cad-border bg-cad-panel p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-cad-text">C. 3D Reconstruction</h2>
            <p className="text-xs text-cad-muted">
              Interactive 3D view of reconstructed point clouds and surface meshes. Drag to orbit, right-drag to pan, scroll to zoom.
            </p>
          </div>
          {latestReconstructionResult && (
            <div className="font-mono text-xs text-cad-muted">
              {latestReconstructionResult.num_registered_images} aligned views ·{" "}
              {latestReconstructionResult.num_sparse_points.toLocaleString()} sparse pts
            </div>
          )}
        </div>

        <Viewport3D simplified heightClass="h-[520px]" />
      </section>

      {/* D. Reconstruction Process */}
      <section className="space-y-3 border border-cad-border bg-cad-panel p-5">
        <div>
          <h2 className="text-sm font-semibold text-cad-text">D. Reconstruction Process</h2>
          <p className="text-xs text-cad-muted">
            Summary of actual conversion stages executed for this project.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <div className="border border-cad-border bg-cad-surface p-3.5 text-xs">
            <div className="font-semibold text-cad-text">1. Camera Alignment</div>
            <p className="mt-1 text-cad-muted">
              {latestRecon
                ? latestRecon.status === "completed" && latestReconstructionResult
                  ? `Aligned ${latestReconstructionResult.num_registered_images} of ${latestRecon.prepared_image_count} prepared image(s) with ${latestReconstructionResult.num_sparse_points.toLocaleString()} tie points.`
                  : latestRecon.status === "failed"
                    ? `Failed: ${latestRecon.error_message ?? "Insufficient overlap."}`
                    : `Status: ${latestRecon.stage.replace(/_/g, " ")}`
                : "Not started yet."}
            </p>
            {latestRecon && (
              <div className="mt-2 text-[11px] text-cad-muted">
                {formatTimestamp(latestRecon.created_at)}
              </div>
            )}
          </div>

          <div className="border border-cad-border bg-cad-surface p-3.5 text-xs">
            <div className="font-semibold text-cad-text">2. Dense &amp; Cleaned Geometry</div>
            <p className="mt-1 text-cad-muted">
              {latestDense?.status === "completed" && latestDense.quality_report
                ? `Dense MVS fused ${latestDense.quality_report.dense_point_count.toLocaleString()} surface points.`
                : latestPcd?.status === "completed" && latestPcd.output_stats
                  ? `Filtered point cloud retained ${latestPcd.output_stats.point_count.toLocaleString()} points (${latestPcd.removed_outliers_count} outliers removed).`
                  : latestDense?.status === "failed"
                    ? `Dense MVS failed: ${latestDense.error_message ?? "Unavailable."}`
                    : "Not generated yet."}
            </p>
          </div>

          <div className="border border-cad-border bg-cad-surface p-3.5 text-xs">
            <div className="font-semibold text-cad-text">3. Surface Mesh &amp; Analysis</div>
            <p className="mt-1 text-cad-muted">
              {latestMesh?.status === "completed" && latestMesh.quality_report
                ? `Reconstructed ${latestMesh.quality_report.triangle_count.toLocaleString()} triangles (${latestMesh.algorithm})${
                    latestFeatureReport
                      ? `; ${latestFeatureReport.features.length} geometric feature(s) recognized.`
                      : "."
                  }`
                : latestMesh?.status === "failed"
                  ? `Meshing failed: ${latestMesh.error_message ?? "Error."}`
                  : "Not generated yet."}
            </p>
          </div>
        </div>
      </section>

      {/* E. Generated CAD */}
      <section className="space-y-4 border border-cad-border bg-cad-panel p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-cad-text">E. Generated CAD &amp; Downloads</h2>
            <p className="text-xs text-cad-muted">
              Measurements, structural classification, quality warnings, and validated downloads.
            </p>
          </div>

          <button
            type="button"
            onClick={() => setStepNoticeOpen((v) => !v)}
            className="flex items-center gap-2 border border-cad-border bg-cad-surface px-4 py-2 text-xs font-medium text-cad-text hover:bg-cad-elevated"
          >
            <FileCode2 className="h-4 w-4 text-cad-muted" />
            <span>Download STEP / STP</span>
            <span className="border border-cad-border bg-cad-panel px-1.5 py-0.5 text-[10px] text-amber-300">
              Planned (Step 11+)
            </span>
          </button>
        </div>

        {stepNoticeOpen && (
          <div className="flex items-start gap-2.5 border border-amber-700/70 bg-amber-950/20 p-3.5 text-xs text-amber-100">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <div>
              <div className="font-semibold">Parametric CAD &amp; STEP Export Not Yet Implemented</div>
              <p className="mt-0.5 text-cad-muted">
                This build covers media upload, sparse/dense 3D reconstruction, point-cloud cleanup, surface meshing, and geometric feature recognition. Parametric B-Rep synthesis and ISO STEP (`.stp` / `.step`) export are scheduled for Step 11+. Use the verified 3D exports below when available.
              </p>
            </div>
          </div>
        )}

        {/* Dimensions & Feature Summary */}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <div className="border border-cad-border bg-cad-surface p-3.5 text-xs">
            <div className="text-[11px] font-semibold text-cad-muted uppercase">
              Measured Dimensions
            </div>
            <div className="mt-1.5 font-mono text-cad-text">
              {bboxExtent
                ? `${bboxExtent[0].toFixed(3)} × ${bboxExtent[1].toFixed(3)} × ${bboxExtent[2].toFixed(3)}`
                : "Unavailable (no 3D model loaded)"}
            </div>
            <div className="mt-1 text-[11px] text-cad-muted">
              Scale:{" "}
              {scaleCalibrated
                ? "Calibrated metric units"
                : "Uncalibrated (unknown units — multi-view relative scale)"}
            </div>
          </div>

          <div className="border border-cad-border bg-cad-surface p-3.5 text-xs">
            <div className="text-[11px] font-semibold text-cad-muted uppercase">
              Geometry &amp; Scene Type
            </div>
            <div className="mt-1.5 text-cad-text">
              {latestFeatureReport
                ? `${latestFeatureReport.geometry_classification.replace(/_/g, " ")}${
                    isRoomProject ? " (Architectural / Room Context)" : ""
                  }`
                : isRoomProject
                  ? "Room / Indoor Space (Pending structural analysis)"
                  : "Pending geometric feature analysis"}
            </div>
            {latestFeatureReport && (
              <div className="mt-1 text-[11px] text-cad-muted">
                Measured features: {measuredCount} · Inferred: {inferredCount} · Confidence:{" "}
                {(latestFeatureReport.cad_readiness.confidence_score * 100).toFixed(0)}%
              </div>
            )}
          </div>

          <div className="border border-cad-border bg-cad-surface p-3.5 text-xs">
            <div className="text-[11px] font-semibold text-cad-muted uppercase">
              CAD Conversion Strategy
            </div>
            <div className="mt-1.5 text-cad-text">
              {latestFeatureReport
                ? latestFeatureReport.cad_readiness.overall_readiness.replace(/_/g, " ")
                : activeMeshCompleted?.geometry_profile
                  ? activeMeshCompleted.geometry_profile.recommended_cad_strategy.replace(/_/g, " ")
                  : "Awaiting mesh & feature analysis"}
            </div>
            <div className="mt-1 text-[11px] text-cad-muted">
              {isRoomProject
                ? "Preserves architectural planes (walls, floors, ceilings) rather than forcing tool primitives."
                : "Adapts between parametric primitives, NURBS surfaces, or mesh fallback."}
            </div>
          </div>
        </div>

        {/* Indoor Room Architectural Summary (when indoor_room detected) */}
        {architecturalReport && (
          <div className="space-y-3 border border-cad-border bg-cad-surface/60 p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-semibold text-cad-text">
                Indoor Room Architectural Analysis
              </div>
              <span className="font-mono text-[11px] text-cad-muted">
                Basis: {architecturalReport.data_basis.replace(/_/g, " ")}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div>
                <div className="text-[11px] text-cad-muted">Floor Plane</div>
                <div className="mt-0.5 text-cad-text">
                  {architecturalReport.floor
                    ? `Detected (${architecturalReport.floor.supporting_points} pts)`
                    : "Not isolated"}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-cad-muted">Ceiling Plane</div>
                <div className="mt-0.5 text-cad-text">
                  {architecturalReport.ceiling
                    ? `Detected (${architecturalReport.ceiling.supporting_points} pts)`
                    : "Not isolated"}
                </div>
              </div>
              <div>
                <div className="text-[11px] text-cad-muted">Wall Planes</div>
                <div className="mt-0.5 text-cad-text">
                  {architecturalReport.walls.length} detected
                </div>
              </div>
              <div>
                <div className="text-[11px] text-cad-muted">Openings / Fixtures</div>
                <div className="mt-0.5 text-cad-text">
                  {architecturalReport.openings.length} inferred ·{" "}
                  {architecturalReport.furniture_or_fixture_clusters.length} cluster(s)
                </div>
              </div>
            </div>

            {architecturalReport.walls.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {architecturalReport.walls.map((w) => (
                  <div
                    key={w.wall_id}
                    className="border border-cad-border bg-cad-panel px-2.5 py-1.5 font-mono text-[11px]"
                  >
                    {w.wall_id}: len {w.length.toFixed(2)} × h {w.height.toFixed(2)} (
                    {w.supporting_points} pts)
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Quality Warnings */}
        {cadWarnings.length > 0 && (
          <div className="border border-amber-700/70 bg-amber-950/20 p-3.5 text-xs">
            <div className="flex items-center gap-1.5 font-semibold text-amber-300">
              <AlertTriangle className="h-4 w-4" />
              <span>Reconstruction Quality &amp; Uncertainty Warnings</span>
            </div>
            <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-cad-muted">
              {cadWarnings.slice(0, 6).map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {/* Real Generated Artifact Downloads */}
        <div className="space-y-2 border-t border-cad-border pt-3">
          <div className="text-xs font-medium text-cad-text">Available 3D Downloads</div>
          {availableArtifacts.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              {availableArtifacts.map((art) => (
                <a
                  key={art.id}
                  href={art.downloadUrl}
                  download
                  className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
                >
                  <Download className="h-3.5 w-3.5 text-cad-accent" />
                  <span>{art.label}</span>
                </a>
              ))}
            </div>
          ) : (
            <div className="flex items-center gap-2 text-xs text-cad-muted">
              <Layers className="h-4 w-4" />
              <span>
                No downloadable 3D geometry files exist yet for this project.
              </span>
            </div>
          )}

          {latestFeature && latestFeature.status === "completed" && (
            <div className="flex items-center gap-1.5 pt-1 text-xs text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" />
              <span>
                Geometric feature report generated ({latestFeature.feature_count} features). Inspect full breakdown in{" "}
                <Link to="/advanced/features" className="underline">
                  Technical Workspace
                </Link>
                .
              </span>
            </div>
          )}
        </div>
      </section>

      {/* Lightbox for inspecting Original Photo */}
      {inspectedPhoto && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4">
          <div className="relative w-full max-w-4xl border border-cad-border bg-cad-panel">
            <div className="flex items-center justify-between border-b border-cad-border px-4 py-2.5 text-xs">
              <span className="font-medium text-cad-text">{inspectedPhoto.original_filename}</span>
              <button
                type="button"
                onClick={() => setInspectedPhoto(null)}
                className="p-1 text-cad-muted hover:text-cad-text"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex max-h-[75vh] items-center justify-center bg-cad-bg p-4">
              <img
                src={getUploadFileUrl(selectedProject.project_id, inspectedPhoto.file_id)}
                alt={inspectedPhoto.original_filename}
                className="max-h-[68vh] w-auto object-contain"
              />
            </div>
          </div>
        </div>
      )}

      {/* Lightbox for inspecting Extracted Frame / Prepared Photo */}
      {inspectedPreparedFile && latestRecon && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4">
          <div className="relative w-full max-w-4xl border border-cad-border bg-cad-panel">
            <div className="flex items-center justify-between border-b border-cad-border px-4 py-2.5 text-xs">
              <span className="font-mono font-medium text-cad-text">{inspectedPreparedFile}</span>
              <button
                type="button"
                onClick={() => setInspectedPreparedFile(null)}
                className="p-1 text-cad-muted hover:text-cad-text"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex max-h-[75vh] items-center justify-center bg-cad-bg p-4">
              <img
                src={getPreparedImageUrl(
                  selectedProject.project_id,
                  latestRecon.job_id,
                  inspectedPreparedFile,
                  false
                )}
                alt={inspectedPreparedFile}
                className="max-h-[68vh] w-auto object-contain"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
