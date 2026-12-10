import { useWorkbench } from "../../context/WorkbenchContext";
import { formatBytes, formatTimestamp, shortUuid } from "../../utils/format";

function formatVec3(vals: number[] | undefined): string {
  if (!vals || vals.length < 3) return "—";
  return `[${vals[0].toFixed(3)}, ${vals[1].toFixed(3)}, ${vals[2].toFixed(3)}]`;
}

export function RightInspector() {
  const {
    selectedProject,
    selectedUpload,
    selectedArtifact,
    loadedGeometryStats,
    showPrimaryLayer,
    setShowPrimaryLayer,
    colmapStatus,
    reconstructions,
    latestReconstructionResult,
    denseReconstructions,
    pointCloudJobs,
    meshJobs,
    featureJobs,
    latestFeatureReport,
  } = useWorkbench();

  const latestRecon = reconstructions[0] ?? null;
  const latestDense = denseReconstructions[0] ?? null;
  const latestPcd = pointCloudJobs[0] ?? null;
  const latestMesh = meshJobs[0] ?? null;
  const latestFeature = featureJobs[0] ?? null;

  return (
    <aside className="flex w-80 shrink-0 flex-col border-l border-cad-border bg-cad-panel">
      <div className="border-b border-cad-border px-3 py-2 text-[11px] font-semibold tracking-wider text-cad-muted uppercase">
        Inspector & Properties
      </div>

      <div className="flex-1 divide-y divide-cad-border overflow-y-auto text-xs">
        {/* Selected 3D Artifact & Live Measurements */}
        <section className="space-y-1.5 p-3">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-cad-muted uppercase">
              Active 3D Artifact
            </span>
            {selectedArtifact && (
              <button
                type="button"
                onClick={() => setShowPrimaryLayer(!showPrimaryLayer)}
                className="border border-cad-border bg-cad-surface px-1.5 py-0.5 font-mono text-[10px] text-cad-text hover:bg-cad-elevated"
              >
                {showPrimaryLayer ? "Visible" : "Hidden"}
              </button>
            )}
          </div>

          {selectedArtifact ? (
            <div className="space-y-1 font-mono text-[11px]">
              <div className="font-sans font-medium text-cad-text">{selectedArtifact.stageLabel}</div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Format</span>
                <span className="uppercase">{selectedArtifact.format}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Job ID</span>
                <span>{shortUuid(selectedArtifact.jobId)}</span>
              </div>
              {loadedGeometryStats ? (
                <>
                  <div className="flex justify-between gap-2">
                    <span className="text-cad-muted">Vertices / Points</span>
                    <span>{loadedGeometryStats.vertexCount.toLocaleString()}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-cad-muted">Triangles / Faces</span>
                    <span>{loadedGeometryStats.faceCount.toLocaleString()}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-cad-muted">Colors</span>
                    <span>{loadedGeometryStats.hasVertexColors ? "Per-vertex RGB" : "Default"}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-cad-muted">BBox Extent</span>
                    <span>{formatVec3(loadedGeometryStats.boundingBox.extent)}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-cad-muted">BBox Center</span>
                    <span>{formatVec3(loadedGeometryStats.boundingBox.center)}</span>
                  </div>
                </>
              ) : (
                <div className="text-cad-muted">Waiting for geometry measurements...</div>
              )}
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Scale</span>
                <span>{selectedArtifact.scaleCalibrated ? "Calibrated" : "Uncalibrated (unknown units)"}</span>
              </div>
            </div>
          ) : (
            <div className="text-cad-muted">No 3D artifact loaded in viewport.</div>
          )}
        </section>

        {/* Project Information */}
        <section className="space-y-1.5 p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">Selected Project</div>
          {selectedProject ? (
            <div className="space-y-1 font-mono text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Name</span>
                <span className="truncate font-sans font-medium text-cad-text">
                  {selectedProject.name}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">ID</span>
                <span>{shortUuid(selectedProject.project_id)}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Images / Videos</span>
                <span>
                  {selectedProject.image_count} / {selectedProject.video_count}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Created</span>
                <span className="text-right">{formatTimestamp(selectedProject.created_at)}</span>
              </div>
            </div>
          ) : (
            <div className="text-cad-muted">No project selected.</div>
          )}
        </section>

        {/* Reconstruction & Downstream Job Telemetry */}
        <section className="space-y-1.5 p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">
            Pipeline Job Statistics
          </div>
          <div className="space-y-1 font-mono text-[11px]">
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">COLMAP</span>
              <span>{colmapStatus?.available ? colmapStatus.version ?? "Ready" : "Unavailable"}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">SfM Job</span>
              <span>{latestRecon ? `${latestRecon.status} (${latestRecon.prepared_image_count} views)` : "Not started"}</span>
            </div>
            {latestReconstructionResult && (
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Sparse Points</span>
                <span>
                  {latestReconstructionResult.num_sparse_points} ({latestReconstructionResult.num_registered_images}/{latestRecon?.prepared_image_count ?? "?"} cams)
                </span>
              </div>
            )}
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Dense MVS</span>
              <span>
                {latestDense
                  ? `${latestDense.status} (${latestDense.quality_report?.dense_point_count?.toLocaleString() ?? latestDense.stage})`
                  : "Not started"}
              </span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Point Clouds</span>
              <span>
                {latestPcd
                  ? `${pointCloudJobs.length} (${latestPcd.output_stats?.point_count ?? latestPcd.status})`
                  : "Not started"}
              </span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Meshes</span>
              <span>
                {latestMesh
                  ? `${meshJobs.length} (${latestMesh.quality_report?.triangle_count ?? latestMesh.status})`
                  : "Not started"}
              </span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Features</span>
              <span>
                {latestFeature
                  ? `${latestFeature.feature_count} (${latestFeature.geometry_classification ?? latestFeature.status})`
                  : "Not started"}
              </span>
            </div>
            {latestFeatureReport && (
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">CAD Strategy</span>
                <span>{latestFeatureReport.cad_readiness.overall_readiness}</span>
              </div>
            )}
          </div>
        </section>

        {/* Selected Upload Metadata */}
        <section className="space-y-1.5 p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">
            Selected Input File
          </div>
          {selectedUpload ? (
            <div className="space-y-1 font-mono text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Original</span>
                <span className="truncate text-cad-text" title={selectedUpload.original_filename}>
                  {selectedUpload.original_filename}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Type</span>
                <span>
                  {selectedUpload.media_type} ({selectedUpload.content_type})
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Size</span>
                <span>{formatBytes(selectedUpload.file_size)}</span>
              </div>
            </div>
          ) : (
            <div className="text-cad-muted">Select an uploaded image or video to inspect metadata.</div>
          )}
        </section>
      </div>
    </aside>
  );
}
