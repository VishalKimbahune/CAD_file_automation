import { AlertCircle, AlertTriangle, CheckCircle2, Download, Layers, Move3d, Play, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { extractApiError } from "../api/client";
import { getDenseFileUrl, getSparseDenseReadiness } from "../api/dense";
import type { DenseEngineId, SparseReadinessAssessment } from "../api/types";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp, shortUuid } from "../utils/format";

export function DenseReconstructionPage() {
  const {
    selectedProject,
    reconstructions,
    denseEngines,
    denseReconstructions,
    triggerDenseReconstruction,
    refreshProjectData,
    setSelectedArtifactId,
    refreshSystemStatus,
  } = useWorkbench();
  const navigate = useNavigate();

  const completedSparse = reconstructions.filter((r) => r.status === "completed");
  const activeDense = denseReconstructions.find((j) =>
    ["queued", "validating", "undistorting", "depth_estimation", "fusion", "evaluating"].includes(
      j.status
    )
  );

  const [selectedSparseId, setSelectedSparseId] = useState<string>("");
  const [selectedEngine, setSelectedEngine] = useState<DenseEngineId>("colmap_mvs");
  const [maxImageSize, setMaxImageSize] = useState<number>(1600);
  const [readiness, setReadiness] = useState<SparseReadinessAssessment | null>(null);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  useEffect(() => {
    if (completedSparse.length === 0) {
      setSelectedSparseId("");
      setReadiness(null);
      return;
    }
    if (!completedSparse.some((r) => r.job_id === selectedSparseId)) {
      setSelectedSparseId(completedSparse[0].job_id);
    }
  }, [completedSparse, selectedSparseId]);

  useEffect(() => {
    if (denseEngines?.recommended_engine) {
      setSelectedEngine(denseEngines.recommended_engine);
    }
  }, [denseEngines]);

  useEffect(() => {
    if (!selectedProject || !selectedSparseId) {
      setReadiness(null);
      return;
    }
    let cancelled = false;
    setReadinessLoading(true);
    setReadinessError(null);
    void getSparseDenseReadiness(selectedProject.project_id, selectedSparseId)
      .then((res) => {
        if (!cancelled) setReadiness(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setReadiness(null);
          setReadinessError(extractApiError(err).message);
        }
      })
      .finally(() => {
        if (!cancelled) setReadinessLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [selectedProject, selectedSparseId]);

  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project to configure dense 3D reconstruction (MVS).
      </div>
    );
  }

  const engineCaps = denseEngines?.engines ?? [];
  const activeEngineMeta = engineCaps.find((e) => e.engine_id === selectedEngine);

  const handleStart = async () => {
    if (!selectedSparseId || starting) return;
    setStarting(true);
    setStartError(null);
    try {
      await triggerDenseReconstruction(selectedSparseId, {
        engine: selectedEngine,
        max_image_size: maxImageSize,
      });
    } catch (err) {
      setStartError(extractApiError(err).message);
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cad-border pb-3">
        <div>
          <h1 className="text-sm font-semibold tracking-wide text-cad-text uppercase">
            Dense 3D Reconstruction (MVS)
          </h1>
          <p className="text-xs text-cad-muted">
            Transform calibrated COLMAP sparse camera poses into a dense multi-view stereo PLY
            point cloud without altering scale or coordinate frame.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            void refreshSystemStatus();
            void refreshProjectData(selectedProject.project_id);
          }}
          className="flex items-center gap-1.5 border border-cad-border bg-cad-panel px-3 py-1.5 text-xs hover:bg-cad-elevated"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Refresh Capabilities</span>
        </button>
      </div>

      {/* Engine Compatibility Matrix */}
      <section className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {engineCaps.map((eng) => (
          <div
            key={eng.engine_id}
            className={`border p-3 text-xs ${
              eng.can_run_dense
                ? "border-emerald-900/70 bg-cad-panel"
                : "border-amber-900/60 bg-cad-panel"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-cad-text">{eng.display_name}</span>
              <span
                className={`border px-1.5 py-0.5 font-mono text-[10px] ${
                  eng.can_run_dense
                    ? "border-emerald-800 bg-emerald-950/60 text-emerald-300"
                    : "border-amber-800 bg-amber-950/50 text-amber-300"
                }`}
              >
                {eng.can_run_dense ? "MVS Ready" : "MVS Unavailable"}
              </span>
            </div>
            <p className="mt-1.5 text-[11px] text-cad-muted">{eng.detail}</p>
            <div className="mt-2 flex flex-wrap gap-2 font-mono text-[10px] text-cad-muted">
              <span>Undistort: {eng.supports_undistortion ? "Yes" : "No"}</span>
              <span>Depth: {eng.supports_depth_estimation ? "Yes" : "No"}</span>
              <span>Fusion: {eng.supports_fusion ? "Yes" : "No"}</span>
              <span>Compute: {eng.cuda_built ? "CUDA" : eng.cpu_capable ? "CPU" : "No-CUDA"}</span>
            </div>
            {eng.installation_requirements.length > 0 && (
              <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-amber-200/90">
                {eng.installation_requirements.map((req, idx) => (
                  <li key={idx}>{req}</li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </section>

      {/* Sparse Selection + Launch Controls */}
      <section className="border border-cad-border bg-cad-panel p-3 text-xs">
        <div className="mb-2 text-[11px] font-semibold text-cad-muted uppercase">
          Source Sparse Reconstruction & Parameters
        </div>

        {completedSparse.length === 0 ? (
          <div className="border border-cad-border bg-cad-surface p-3 text-cad-muted">
            No completed sparse COLMAP reconstruction exists for this project yet. Run Stage 2
            (COLMAP SfM) before dense MVS.
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <div className="md:col-span-2">
              <label className="mb-1 block text-[11px] text-cad-muted">
                Completed Sparse Job
              </label>
              <select
                value={selectedSparseId}
                onChange={(e) => setSelectedSparseId(e.target.value)}
                className="w-full border border-cad-border bg-cad-surface px-2.5 py-1.5 text-xs text-cad-text"
              >
                {completedSparse.map((r) => (
                  <option key={r.job_id} value={r.job_id}>
                    {shortUuid(r.job_id)} — {r.engine.toUpperCase()} ({r.prepared_image_count}{" "}
                    prepared images)
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-cad-muted">Dense Engine</label>
              <select
                value={selectedEngine}
                onChange={(e) => setSelectedEngine(e.target.value as DenseEngineId)}
                className="w-full border border-cad-border bg-cad-surface px-2.5 py-1.5 text-xs text-cad-text"
              >
                <option value="colmap_mvs">COLMAP Dense MVS</option>
                <option value="openmvs">OpenMVS (CPU-Capable)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-cad-muted">Max Image Size (px)</label>
              <input
                type="number"
                min={256}
                max={4096}
                step={100}
                value={maxImageSize}
                onChange={(e) => setMaxImageSize(Number(e.target.value) || 1600)}
                className="w-full border border-cad-border bg-cad-surface px-2.5 py-1.5 font-mono text-xs text-cad-text"
              />
            </div>
          </div>
        )}

        {/* Sparse Readiness Diagnostic */}
        {readinessLoading && (
          <div className="mt-3 text-[11px] text-cad-muted">Evaluating sparse model coverage...</div>
        )}
        {readinessError && (
          <div className="mt-3 border border-red-800/70 bg-red-950/30 p-2.5 text-[11px] text-red-200">
            {readinessError}
          </div>
        )}
        {readiness && (
          <div
            className={`mt-3 border p-3 ${
              readiness.suitable_for_dense
                ? "border-emerald-900/70 bg-cad-surface"
                : "border-amber-800/80 bg-amber-950/25"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold">
                {readiness.suitable_for_dense ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                ) : (
                  <AlertTriangle className="h-4 w-4 text-amber-400" />
                )}
                <span>
                  Sparse Model Assessment:{" "}
                  {readiness.suitable_for_dense
                    ? "Suitable for Dense MVS"
                    : "Insufficient Coverage for Reliable Dense MVS"}
                </span>
              </div>
              <span className="font-mono text-[11px] text-cad-muted">
                Frame: {readiness.coordinate_frame}
              </span>
            </div>

            <div className="mt-2 grid grid-cols-2 gap-2 font-mono text-[11px] sm:grid-cols-4">
              <div>
                <span className="text-cad-muted">Input Photos:</span> {readiness.input_photographs}
              </div>
              <div>
                <span className="text-cad-muted">Registered Cams:</span>{" "}
                {readiness.registered_cameras}
              </div>
              <div>
                <span className="text-cad-muted">Unregistered:</span>{" "}
                {readiness.rejected_or_unregistered_photographs}
              </div>
              <div>
                <span className="text-cad-muted">Sparse Points:</span>{" "}
                {readiness.sparse_point_count}
              </div>
            </div>

            {readiness.blocking_reasons.length > 0 && (
              <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-red-200">
                {readiness.blocking_reasons.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            )}

            {readiness.warnings.length > 0 && (
              <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-amber-200">
                {readiness.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            )}

            {readiness.recommendations.length > 0 && (
              <div className="mt-2 border-t border-cad-border pt-2">
                <div className="text-[10px] font-semibold text-cad-muted uppercase">
                  Required Coverage Recommendations
                </div>
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-cad-text">
                  {readiness.recommendations.map((rec, i) => (
                    <li key={i}>{rec}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => {
              if (selectedSparseId) {
                setSelectedArtifactId(`sparse-${selectedSparseId}`);
                navigate("/");
              }
            }}
            disabled={!selectedSparseId}
            className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs hover:bg-cad-elevated disabled:opacity-40"
          >
            <Layers className="h-3.5 w-3.5 text-cad-accent" />
            <span>Inspect Source Sparse Cloud in 3D</span>
          </button>

          <button
            type="button"
            onClick={() => void handleStart()}
            disabled={
              starting ||
              Boolean(activeDense) ||
              !selectedSparseId ||
              !readiness?.suitable_for_dense ||
              !activeEngineMeta?.can_run_dense
            }
            className="flex items-center gap-1.5 bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            <span>
              {starting
                ? "Queuing..."
                : activeDense
                  ? `Running (${activeDense.stage})`
                  : "Start Dense Reconstruction"}
            </span>
          </button>
        </div>

        {startError && (
          <div className="mt-3 flex items-start gap-2 border border-red-800/80 bg-red-950/30 p-2.5 text-xs text-red-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
            <span>{startError}</span>
          </div>
        )}
      </section>

      {/* Dense Jobs List */}
      <section className="border border-cad-border bg-cad-panel">
        <div className="border-b border-cad-border px-3 py-2 text-xs font-semibold uppercase">
          Dense MVS Jobs ({denseReconstructions.length})
        </div>
        {denseReconstructions.length === 0 ? (
          <div className="p-6 text-center text-xs text-cad-muted">
            No dense MVS reconstruction jobs executed in this project yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                  <th className="px-3 py-2 font-medium">Job ID</th>
                  <th className="px-3 py-2 font-medium">Engine</th>
                  <th className="px-3 py-2 font-medium">Status / Stage</th>
                  <th className="px-3 py-2 font-medium">Dense Points</th>
                  <th className="px-3 py-2 font-medium">Reg. Cams</th>
                  <th className="px-3 py-2 font-medium">Duration</th>
                  <th className="px-3 py-2 text-right font-medium">Artifact</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cad-border">
                {denseReconstructions.map((job) => (
                  <tr key={job.job_id}>
                    <td className="px-3 py-2 font-mono text-[11px]">{shortUuid(job.job_id)}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{job.engine}</td>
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
                      {job.error_message && (
                        <div className="text-[10px] text-red-300">{job.error_message}</div>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.quality_report?.dense_point_count?.toLocaleString() ?? "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.quality_report
                        ? `${job.quality_report.registered_cameras}/${job.quality_report.input_photographs}`
                        : "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                      {job.quality_report?.processing_duration_seconds != null
                        ? `${job.quality_report.processing_duration_seconds}s`
                        : formatTimestamp(job.created_at)}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {job.status === "completed" && job.output_ply_relative_path ? (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedArtifactId(`dense-${job.job_id}`);
                              navigate("/");
                            }}
                            className="inline-flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] hover:bg-cad-elevated"
                          >
                            <Move3d className="h-3 w-3 text-cad-accent" />
                            <span>View 3D</span>
                          </button>
                          <a
                            href={getDenseFileUrl(selectedProject.project_id, job.job_id)}
                            download
                            className="inline-flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] hover:bg-cad-elevated"
                          >
                            <Download className="h-3 w-3" />
                            <span>PLY</span>
                          </a>
                        </div>
                      ) : (
                        <span className="font-mono text-[11px] text-cad-muted">—</span>
                      )}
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
