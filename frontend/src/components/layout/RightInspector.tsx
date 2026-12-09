import { useWorkbench } from "../../context/WorkbenchContext";
import { formatBytes, formatTimestamp, shortUuid } from "../../utils/format";

export function RightInspector() {
  const {
    selectedProject,
    selectedUpload,
    colmapStatus,
    hybridEngines,
    reconstructions,
    latestReconstructionResult,
    pointCloudJobs,
    meshJobs,
    featureJobs,
  } = useWorkbench();

  const latestRecon = reconstructions[0] ?? null;
  const latestPcd = pointCloudJobs[0] ?? null;
  const latestMesh = meshJobs[0] ?? null;
  const latestFeature = featureJobs[0] ?? null;

  return (
    <aside className="flex w-72 shrink-0 flex-col border-l border-cad-border bg-cad-panel">
      <div className="border-b border-cad-border px-3 py-2 text-[11px] font-semibold tracking-wider text-cad-muted uppercase">
        Inspector
      </div>

      <div className="flex-1 divide-y divide-cad-border overflow-y-auto text-xs">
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

        <section className="space-y-1.5 p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">Uploaded File</div>
          {selectedUpload ? (
            <div className="space-y-1 font-mono text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Original</span>
                <span className="truncate text-cad-text" title={selectedUpload.original_filename}>
                  {selectedUpload.original_filename}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Stored</span>
                <span className="truncate" title={selectedUpload.stored_filename}>
                  {selectedUpload.stored_filename}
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
            <div className="text-cad-muted">Select an uploaded file to inspect metadata.</div>
          )}
        </section>

        <section className="space-y-1.5 p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">
            Processing Configuration
          </div>
          <div className="space-y-1 font-mono text-[11px]">
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Primary Engine</span>
              <span>{hybridEngines?.default_engine ?? "colmap"}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">COLMAP</span>
              <span>{colmapStatus?.available ? colmapStatus.version ?? "Ready" : "Unavailable"}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Compute</span>
              <span>{colmapStatus?.gpu_enabled ? "GPU" : "CPU-only"}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">VRAM Budget</span>
              <span>{hybridEngines ? `${hybridEngines.gpu_vram_budget_gb} GB` : "6.0 GB"}</span>
            </div>
          </div>
        </section>

        <section className="space-y-1.5 p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">
            Reconstruction Status
          </div>
          {latestRecon ? (
            <div className="space-y-1 font-mono text-[11px]">
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Status</span>
                <span
                  className={
                    latestRecon.status === "completed"
                      ? "text-emerald-400"
                      : latestRecon.status === "failed"
                        ? "text-red-400"
                        : "text-blue-400"
                  }
                >
                  {latestRecon.status}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Stage</span>
                <span>{latestRecon.stage}</span>
              </div>
              <div className="flex justify-between gap-2">
                <span className="text-cad-muted">Prepared Views</span>
                <span>{latestRecon.prepared_image_count}</span>
              </div>
              {latestReconstructionResult && (
                <>
                  <div className="flex justify-between gap-2">
                    <span className="text-cad-muted">Reg. Images</span>
                    <span>{latestReconstructionResult.num_registered_images}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-cad-muted">Sparse Points</span>
                    <span>{latestReconstructionResult.num_sparse_points}</span>
                  </div>
                </>
              )}
              {latestRecon.error_message && (
                <div className="mt-1 border border-red-900/60 bg-red-950/30 p-1.5 font-sans text-[11px] text-red-300">
                  {latestRecon.error_message}
                </div>
              )}
            </div>
          ) : (
            <div className="text-cad-muted">No reconstruction job run yet.</div>
          )}
        </section>

        <section className="space-y-1.5 p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">
            Geometry Summary
          </div>
          <div className="space-y-1 font-mono text-[11px]">
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Point Clouds</span>
              <span>{latestPcd ? `${pointCloudJobs.length} (${latestPcd.status})` : "None"}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Meshes</span>
              <span>{latestMesh ? `${meshJobs.length} (${latestMesh.status})` : "None"}</span>
            </div>
            <div className="flex justify-between gap-2">
              <span className="text-cad-muted">Features</span>
              <span>
                {latestFeature
                  ? `${latestFeature.feature_count} (${latestFeature.geometry_classification ?? latestFeature.overall_cad_readiness ?? latestFeature.status})`
                  : "None"}
              </span>
            </div>
          </div>
        </section>
      </div>
    </aside>
  );
}
