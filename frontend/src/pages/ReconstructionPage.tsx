import { AlertCircle, AlertTriangle, CheckCircle2, Download, Move3d, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { extractApiError } from "../api/client";
import { getSparseDenseReadiness } from "../api/dense";
import { getReconstructionSparsePlyUrl } from "../api/reconstructions";
import type { ReconstructionEngineType, SparseReadinessAssessment } from "../api/types";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp, shortUuid } from "../utils/format";

export function ReconstructionPage() {
  const {
    selectedProject,
    colmapStatus,
    hybridEngines,
    reconstructions,
    latestReconstructionResult,
    triggerReconstruction,
    refreshProjectData,
    setSelectedArtifactId,
  } = useWorkbench();
  const navigate = useNavigate();

  const [selectedEngine, setSelectedEngine] = useState<ReconstructionEngineType>("colmap");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [readiness, setReadiness] = useState<SparseReadinessAssessment | null>(null);

  const latestJob = reconstructions[0] ?? null;

  useEffect(() => {
    if (!selectedProject || !latestReconstructionResult) {
      setReadiness(null);
      return;
    }
    let cancelled = false;
    void getSparseDenseReadiness(selectedProject.project_id, latestReconstructionResult.job_id)
      .then((res) => {
        if (!cancelled) setReadiness(res);
      })
      .catch(() => {
        if (!cancelled) setReadiness(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedProject, latestReconstructionResult]);

  const activeJob = reconstructions.find((j) =>
    [
      "queued",
      "preparing",
      "feature_extraction",
      "feature_matching",
      "sparse_reconstruction",
    ].includes(j.status)
  );

  const handleStart = async () => {
    if (!selectedProject || starting) return;
    setStarting(true);
    setError(null);
    try {
      await triggerReconstruction(selectedEngine);
    } catch (err) {
      setError(extractApiError(err).message);
    } finally {
      setStarting(false);
    }
  };

  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project before configuring 3D reconstruction.
      </div>
    );
  }

  const engineCapabilities = hybridEngines?.engines ?? [];
  const selectedEngineMeta = engineCapabilities.find((e) => e.engine_id === selectedEngine);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between border-b border-cad-border pb-3">
        <div>
          <h1 className="text-sm font-semibold tracking-wide text-cad-text uppercase">
            3D Reconstruction (SfM)
          </h1>
          <p className="text-xs text-cad-muted">
            Run COLMAP sparse Structure-from-Motion on uploaded photographs and video frames.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refreshProjectData(selectedProject.project_id)}
          className="border border-cad-border bg-cad-panel px-3 py-1.5 text-xs hover:bg-cad-elevated"
        >
          Refresh Status
        </button>
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <div className="border border-cad-border bg-cad-panel p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">Input Media</div>
          <div className="mt-2 space-y-1 font-mono text-xs">
            <div className="flex justify-between">
              <span className="text-cad-muted">Uploaded Images</span>
              <span>{selectedProject.image_count}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-cad-muted">Uploaded Videos</span>
              <span>{selectedProject.video_count}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-cad-muted">Total Inputs</span>
              <span>{selectedProject.total_files}</span>
            </div>
          </div>
        </div>

        <div className="border border-cad-border bg-cad-panel p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">
            COLMAP Availability
          </div>
          <div className="mt-2 space-y-1 font-mono text-xs">
            <div className="flex justify-between">
              <span className="text-cad-muted">Status</span>
              <span className={colmapStatus?.available ? "text-emerald-400" : "text-amber-400"}>
                {colmapStatus?.available ? "Available" : "Unavailable"}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-cad-muted">Version</span>
              <span>{colmapStatus?.version ?? "—"}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-cad-muted">Mode</span>
              <span>{colmapStatus?.gpu_enabled ? "GPU" : "CPU-only"}</span>
            </div>
          </div>
        </div>

        <div className="border border-cad-border bg-cad-panel p-3">
          <div className="text-[11px] font-semibold text-cad-muted uppercase">
            Reconstruction Engine
          </div>
          <div className="mt-2 space-y-2">
            <select
              value={selectedEngine}
              onChange={(e) => setSelectedEngine(e.target.value as ReconstructionEngineType)}
              className="w-full border border-cad-border bg-cad-surface px-2.5 py-1 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
            >
              <option value="colmap">COLMAP (Traditional SfM — Primary)</option>
              <option value="vggt">VGGT (Optional AI — Disabled/Stub)</option>
              <option value="pi3">Pi3 (Optional AI — Disabled/Stub)</option>
            </select>

            <button
              type="button"
              onClick={() => void handleStart()}
              disabled={
                starting ||
                Boolean(activeJob) ||
                selectedProject.total_files === 0 ||
                selectedEngine !== "colmap"
              }
              className="flex w-full items-center justify-center gap-1.5 bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              <span>
                {starting
                  ? "Queuing..."
                  : activeJob
                    ? `Running (${activeJob.stage})`
                    : "Start Reconstruction"}
              </span>
            </button>
          </div>
        </div>
      </div>

      {selectedEngineMeta && !selectedEngineMeta.implemented && (
        <div className="border border-amber-800/80 bg-amber-950/30 p-3 text-xs text-amber-200">
          {selectedEngineMeta.detail}
        </div>
      )}

      {selectedProject.total_files === 0 && (
        <div className="border border-cad-border bg-cad-panel p-3 text-xs text-cad-muted">
          Upload images or videos in the Upload Workspace before starting a reconstruction job.
        </div>
      )}

      {error && (
        <div className="flex items-start gap-2 border border-red-800/80 bg-red-950/30 p-3 text-xs text-red-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <span>{error}</span>
        </div>
      )}

      {latestJob?.status === "failed" && (
        <section className="border border-red-800/80 bg-red-950/25 p-3 text-xs">
          <div className="flex items-center gap-2 font-semibold text-red-300 uppercase">
            <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
            <span>Latest Reconstruction Failed ({shortUuid(latestJob.job_id)})</span>
          </div>
          <div className="mt-1.5 text-red-200">
            {latestJob.error_message ?? "COLMAP failed to reconstruct a valid sparse model."}
          </div>
          <div className="mt-2 border-t border-red-900/50 pt-2 text-[11px] text-cad-muted">
            <div className="font-semibold text-cad-text">Recommended Actions:</div>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">
              <li>
                Capture 25–40 sharp photographs around the full 360° perimeter with 60–80% overlap between adjacent views.
              </li>
              <li>
                Upload original camera images instead of messaging-app (WhatsApp/Telegram) compressed copies.
              </li>
              <li>
                Place small, glossy, or translucent objects on a matte textured surface (e.g. newspaper or craft paper) under diffuse lighting to prevent tile glare and background distraction.
              </li>
            </ul>
          </div>
        </section>
      )}

      {latestReconstructionResult && (
        <section
          className={`border bg-cad-panel p-3 text-xs ${
            readiness && !readiness.suitable_for_dense
              ? "border-amber-700/80"
              : "border-emerald-900/60"
          }`}
        >
          <div
            className={`mb-2 flex items-center gap-2 font-semibold uppercase ${
              readiness && !readiness.suitable_for_dense
                ? "text-amber-300"
                : "text-emerald-400"
            }`}
          >
            {readiness && !readiness.suitable_for_dense ? (
              <AlertTriangle className="h-4 w-4" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )}
            <span>
              {readiness && !readiness.suitable_for_dense
                ? "Latest Sparse Result (Partial / Limited Coverage)"
                : "Latest Validated Sparse Result"}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-2 font-mono sm:grid-cols-4">
            <div>
              <div className="text-[11px] text-cad-muted">Cameras</div>
              <div>{latestReconstructionResult.num_cameras}</div>
            </div>
            <div>
              <div className="text-[11px] text-cad-muted">Registered Images</div>
              <div>
                {latestReconstructionResult.num_registered_images}
                {readiness ? ` / ${readiness.input_photographs}` : ""}
              </div>
            </div>
            <div>
              <div className="text-[11px] text-cad-muted">Sparse 3D Points</div>
              <div>{latestReconstructionResult.num_sparse_points}</div>
            </div>
            <div>
              <div className="text-[11px] text-cad-muted">Format</div>
              <div>{latestReconstructionResult.format}</div>
            </div>
          </div>
          <div className="mt-2 text-[11px] text-cad-muted">{latestReconstructionResult.note}</div>

          {readiness &&
            (readiness.blocking_reasons.length > 0 ||
              readiness.warnings.length > 0 ||
              readiness.recommendations.length > 0) && (
              <div className="mt-3 space-y-2 border-t border-cad-border pt-2.5 text-[11px]">
                {readiness.blocking_reasons.length > 0 && (
                  <ul className="list-disc space-y-0.5 pl-4 text-red-300">
                    {readiness.blocking_reasons.map((reason, idx) => (
                      <li key={idx}>{reason}</li>
                    ))}
                  </ul>
                )}
                {readiness.warnings.length > 0 && (
                  <ul className="list-disc space-y-0.5 pl-4 text-amber-200">
                    {readiness.warnings.map((warning, idx) => (
                      <li key={idx}>{warning}</li>
                    ))}
                  </ul>
                )}
                {readiness.recommendations.length > 0 && (
                  <div className="text-cad-muted">
                    <div className="font-semibold text-cad-text">Recommendations:</div>
                    <ul className="mt-0.5 list-disc space-y-0.5 pl-4">
                      {readiness.recommendations.map((rec, idx) => (
                        <li key={idx}>{rec}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          <div className="mt-3 flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setSelectedArtifactId(`sparse-${latestReconstructionResult.job_id}`);
                navigate("/advanced");
              }}
              className="flex items-center gap-1.5 bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover"
            >
              <Move3d className="h-3.5 w-3.5" />
              <span>Inspect Sparse Point Cloud in 3D</span>
            </button>
            <a
              href={getReconstructionSparsePlyUrl(
                selectedProject.project_id,
                latestReconstructionResult.job_id
              )}
              download
              className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Download Sparse PLY</span>
            </a>
            <Link
              to="/advanced/dense"
              className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
            >
              <span>Dense MVS &amp; Readiness</span>
            </Link>
          </div>
        </section>
      )}

      <section className="border border-cad-border bg-cad-panel">
        <div className="border-b border-cad-border px-3 py-2 text-xs font-semibold uppercase">
          Reconstruction Jobs ({reconstructions.length})
        </div>

        {reconstructions.length === 0 ? (
          <div className="p-6 text-center text-xs text-cad-muted">
            No reconstruction jobs have been started for this project.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                  <th className="px-3 py-2 font-medium">Job ID</th>
                  <th className="px-3 py-2 font-medium">Engine</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Stage</th>
                  <th className="px-3 py-2 font-medium">Prepared Views</th>
                  <th className="px-3 py-2 font-medium">Created</th>
                  <th className="px-3 py-2 font-medium">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cad-border">
                {reconstructions.map((job) => (
                  <tr key={job.job_id} className="hover:bg-cad-surface/60">
                    <td className="px-3 py-2 font-mono text-[11px]">{shortUuid(job.job_id)}</td>
                    <td className="px-3 py-2 font-mono text-[11px] uppercase">{job.engine}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      <span
                        className={
                          job.status === "completed"
                            ? "text-emerald-400"
                            : job.status === "failed"
                              ? "text-red-400"
                              : "text-blue-400"
                        }
                      >
                        {job.status}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">{job.stage}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.prepared_image_count}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                      {formatTimestamp(job.created_at)}
                    </td>
                    <td className="px-3 py-2 text-[11px] text-red-300">
                      {job.error_message ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
