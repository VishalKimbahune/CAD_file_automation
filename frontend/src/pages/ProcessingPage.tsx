import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Loader2,
  Play,
  RefreshCw,
  Sliders,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { extractApiError } from "../api/client";
import { getSparseDenseReadiness } from "../api/dense";
import { getReconstructionLogs, getReconstructionMediaAnalysis } from "../api/reconstructions";
import type {
  ReconstructionLogsResponse,
  ReconstructionMediaAnalysisResponse,
  SparseReadinessAssessment,
} from "../api/types";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp, shortUuid } from "../utils/format";

type StepState = "completed" | "in_progress" | "failed" | "skipped" | "pending";

interface UserStageRow {
  stepNumber: number;
  title: string;
  state: StepState;
  detail: string;
}

const ACTIVE_SFM = new Set([
  "queued",
  "preparing",
  "feature_extraction",
  "feature_matching",
  "sparse_reconstruction",
]);

const ACTIVE_DENSE = new Set([
  "queued",
  "validating",
  "undistorting",
  "depth_estimation",
  "fusion",
  "evaluating",
]);

export function ProcessingPage() {
  const { projectId } = useParams<{ projectId?: string }>();
  const navigate = useNavigate();
  const {
    selectedProject,
    selectProject,
    refreshProjectData,
    colmapStatus,
    denseEngines,
    hybridEngines,
    reconstructions,
    latestReconstructionResult,
    denseReconstructions,
    pointCloudJobs,
    meshJobs,
    featureJobs,
    latestFeatureReport,
    availableArtifacts,
    triggerReconstruction,
  } = useWorkbench();

  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const [readiness, setReadiness] = useState<SparseReadinessAssessment | null>(null);
  const [mediaAnalysis, setMediaAnalysis] = useState<ReconstructionMediaAnalysisResponse | null>(null);
  const [logs, setLogs] = useState<ReconstructionLogsResponse | null>(null);
  const [loadingLogs, setLoadingLogs] = useState(false);

  useEffect(() => {
    if (projectId && selectedProject?.project_id !== projectId) {
      void selectProject(projectId);
    }
  }, [projectId, selectedProject?.project_id, selectProject]);

  const latestRecon = reconstructions[0] ?? null;
  const latestDense = denseReconstructions[0] ?? null;
  const latestPcd = pointCloudJobs[0] ?? null;
  const latestMesh = meshJobs[0] ?? null;
  const latestFeat = featureJobs[0] ?? null;

  useEffect(() => {
    if (!selectedProject || !latestRecon) {
      setMediaAnalysis(null);
      return;
    }
    let cancelled = false;
    void getReconstructionMediaAnalysis(selectedProject.project_id, latestRecon.job_id)
      .then((res) => {
        if (!cancelled) setMediaAnalysis(res);
      })
      .catch(() => {
        if (!cancelled) setMediaAnalysis(null);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedProject, latestRecon]);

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

  useEffect(() => {
    if (!diagnosticsOpen || !selectedProject || !latestRecon) {
      return;
    }
    let cancelled = false;
    setLoadingLogs(true);
    void getReconstructionLogs(selectedProject.project_id, latestRecon.job_id)
      .then((res) => {
        if (!cancelled) setLogs(res);
      })
      .catch(() => {
        if (!cancelled) setLogs(null);
      })
      .finally(() => {
        if (!cancelled) setLoadingLogs(false);
      });
    return () => {
      cancelled = true;
    };
  }, [diagnosticsOpen, selectedProject, latestRecon]);

  if (!selectedProject) {
    return (
      <div className="mx-auto max-w-4xl py-10">
        <div className="border border-cad-border bg-cad-panel p-8 text-center text-xs text-cad-muted">
          No project selected. Choose one from{" "}
          <Link to="/projects" className="text-cad-accent hover:underline">
            My Projects
          </Link>{" "}
          or{" "}
          <Link to="/create" className="text-cad-accent hover:underline">
            Create New
          </Link>
          .
        </div>
      </div>
    );
  }

  const sfmRunning = Boolean(latestRecon && ACTIVE_SFM.has(latestRecon.status));
  const denseRunning = Boolean(latestDense && ACTIVE_DENSE.has(latestDense.status));
  const meshRunning = Boolean(
    latestMesh && (latestMesh.status === "queued" || latestMesh.status === "processing")
  );
  const featRunning = Boolean(
    latestFeat && (latestFeat.status === "queued" || latestFeat.status === "processing")
  );
  const anyRunning = sfmRunning || denseRunning || meshRunning || featRunning;

  const handleStartOrRetry = async () => {
    if (starting || anyRunning) return;
    setStarting(true);
    setStartError(null);
    try {
      await triggerReconstruction("colmap");
    } catch (err) {
      setStartError(extractApiError(err).message);
    } finally {
      setStarting(false);
    }
  };

  // Derive 9 understandable steps from real backend state only
  const pastPrep =
    Boolean(latestRecon) &&
    latestRecon.status !== "queued" &&
    latestRecon.status !== "preparing";

  const sceneCategory = mediaAnalysis?.scene_classification?.category ?? null;
  const videoDiag = mediaAnalysis?.prepared_media?.video_diagnostics?.[0] ?? null;

  const step1State: StepState = selectedProject.total_files > 0 ? "completed" : "pending";
  const step1Detail =
    selectedProject.total_files > 0
      ? `${selectedProject.image_count} photograph(s) and ${selectedProject.video_count} video(s) verified.${
          sceneCategory ? ` Scene routed as: ${sceneCategory.replace(/_/g, " ")}.` : ""
        }`
      : "Waiting for uploaded photographs or videos.";

  const step2State: StepState =
    selectedProject.video_count === 0
      ? "skipped"
      : !latestRecon || latestRecon.status === "queued"
        ? "pending"
        : latestRecon.status === "preparing"
          ? "in_progress"
          : latestRecon.status === "failed" && latestRecon.stage === "preparing"
            ? "failed"
            : "completed";
  const step2Detail =
    selectedProject.video_count === 0
      ? "Skipped — only photographs uploaded."
      : step2State === "completed" && latestRecon
        ? `Extracted ${latestRecon.extracted_video_frame_count} sharpest keyframe(s)${
            videoDiag
              ? ` from ${videoDiag.decoded_frames} decoded frames (${videoDiag.duration_seconds}s, ${videoDiag.rejected_blur_count} blurred & ${videoDiag.rejected_duplicate_count} duplicate frames filtered).`
              : "."
          }`
        : step2State === "in_progress"
          ? "Decoding video and selecting sharpest non-duplicate keyframes..."
          : "Pending video frame extraction.";

  const step3State: StepState =
    !latestRecon || latestRecon.status === "queued"
      ? "pending"
      : latestRecon.status === "preparing" || latestRecon.stage === "cleaning_geometry"
        ? "in_progress"
        : latestRecon.status === "failed" && latestRecon.stage === "preparing"
          ? "failed"
          : pastPrep
            ? "completed"
            : "pending";
  const step3Detail =
    step3State === "completed" && latestRecon
      ? `${latestRecon.prepared_image_count} image(s) standardized cleanly without altering originals.${
          latestPcd?.status === "completed"
            ? ` Point-cloud noise filtering removed ${latestPcd.removed_outliers_count} outlier(s).`
            : ""
        }`
      : step3State === "in_progress"
        ? "Normalizing orientation and resolution..."
        : step3State === "failed"
          ? latestRecon?.error_message ?? "Failed to prepare images."
          : "Waiting to prepare uploaded media.";

  const step4State: StepState = !latestRecon
    ? "pending"
    : latestRecon.status === "feature_extraction" ||
        latestRecon.status === "feature_matching" ||
        latestRecon.status === "sparse_reconstruction"
      ? "in_progress"
      : latestRecon.status === "completed"
        ? "completed"
        : latestRecon.status === "failed" && latestRecon.stage !== "preparing"
          ? "failed"
          : "pending";
  const step4Detail =
    step4State === "completed" && latestReconstructionResult && latestRecon
      ? `Aligned ${latestReconstructionResult.num_registered_images} of ${latestRecon.prepared_image_count} camera view(s).`
      : step4State === "in_progress" && latestRecon
        ? `Running stage: ${latestRecon.stage.replace(/_/g, " ")}.`
        : step4State === "failed"
          ? latestRecon?.error_message ?? "Camera estimation failed."
          : "Waiting to estimate camera positions.";

  const step5State: StepState = denseRunning
    ? "in_progress"
    : latestDense?.status === "completed"
      ? "completed"
      : latestDense?.status === "failed"
        ? "failed"
        : latestRecon?.status === "completed"
          ? "completed"
          : latestRecon?.status === "failed"
            ? "failed"
            : "pending";
  const step5Detail =
    latestDense?.status === "completed" && latestDense.quality_report
      ? `Generated dense 3D geometry with ${latestDense.quality_report.dense_point_count.toLocaleString()} points.`
      : denseRunning && latestDense
        ? `Dense stereo reconstruction (${latestDense.stage.replace(/_/g, " ")})...`
        : latestDense?.status === "failed"
          ? latestDense.error_message ?? "Dense reconstruction failed."
          : latestRecon?.status === "completed" && latestReconstructionResult
            ? `Generated sparse 3D structure with ${latestReconstructionResult.num_sparse_points.toLocaleString()} points.${
                denseEngines?.recommended_engine
                  ? " Dense MVS can be started from Results or Advanced."
                  : " Dense MVS is not configured locally (requires CUDA COLMAP or OpenMVS)."
              }`
            : "Waiting for 3D geometry reconstruction.";

  const step6State: StepState = meshRunning
    ? "in_progress"
    : latestMesh?.status === "completed"
      ? "completed"
      : latestMesh?.status === "failed"
        ? "failed"
        : "pending";
  const step6Detail =
    latestMesh?.status === "completed" && latestMesh.quality_report
      ? `Mesh built (${latestMesh.quality_report.triangle_count.toLocaleString()} triangles, ${latestMesh.quality_report.vertex_count.toLocaleString()} vertices, ${latestMesh.algorithm.replace(/_/g, " ")}).`
      : meshRunning
        ? "Generating and optimizing surface mesh..."
        : latestMesh?.status === "failed"
          ? latestMesh.error_message ?? "Mesh generation failed."
          : "Not run yet — run from Results or Advanced once a dense/processed point cloud exists.";

  const step7State: StepState =
    latestMesh?.status === "completed" || latestFeat?.status === "completed"
      ? "completed"
      : "pending";
  const step7Detail =
    latestFeatureReport
      ? `Evaluated surface completeness (${latestFeatureReport.mesh_quality_warnings.length} warning(s)); measured and inferred geometry separated.`
      : latestMesh?.status === "completed" && latestMesh.quality_report
        ? latestMesh.quality_report.is_watertight
          ? "Surface is watertight; no major missing shell regions detected."
          : `Detected ${latestMesh.quality_report.boundary_loop_count} open boundary loop(s); missing regions remain marked honestly.`
        : "Pending surface mesh completion.";

  const step8State: StepState = featRunning
    ? "in_progress"
    : latestFeatureReport
      ? "completed"
      : latestFeat?.status === "failed"
        ? "failed"
        : "pending";
  const step8Detail = latestFeatureReport
    ? `Geometric analysis complete (${latestFeatureReport.features.length} feature(s) extracted, readiness: ${latestFeatureReport.cad_readiness.overall_readiness.replace(/_/g, " ")}). Parametric STEP B-Rep generation is planned for Step 11+.`
    : featRunning
      ? "Analyzing planar, cylindrical, curved, and room geometry..."
      : "Geometric feature analysis runs after mesh creation; STEP B-Rep synthesis is planned for Step 11+.";

  const step9State: StepState = availableArtifacts.length > 0 ? "completed" : "pending";
  const step9Detail =
    availableArtifacts.length > 0
      ? `${availableArtifacts.length} 3D artifact(s) validated for download (.PLY / .GLB / .STL where generated). STEP (.stp) export is planned for Step 11+.`
      : "Pending 3D output validation.";

  const steps: UserStageRow[] = [
    { stepNumber: 1, title: "Analyzing input", state: step1State, detail: step1Detail },
    {
      stepNumber: 2,
      title: "Extracting useful frames (for video)",
      state: step2State,
      detail: step2Detail,
    },
    {
      stepNumber: 3,
      title: "Cleaning images and removing noise",
      state: step3State,
      detail: step3Detail,
    },
    { stepNumber: 4, title: "Estimating camera positions", state: step4State, detail: step4Detail },
    { stepNumber: 5, title: "Reconstructing 3D geometry", state: step5State, detail: step5Detail },
    { stepNumber: 6, title: "Generating and refining the mesh", state: step6State, detail: step6Detail },
    {
      stepNumber: 7,
      title: "Estimating missing geometry where possible",
      state: step7State,
      detail: step7Detail,
    },
    { stepNumber: 8, title: "Generating CAD", state: step8State, detail: step8Detail },
    {
      stepNumber: 9,
      title: "Validating and preparing the export",
      state: step9State,
      detail: step9Detail,
    },
  ];

  const renderStateIcon = (state: StepState) => {
    if (state === "completed") return <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />;
    if (state === "in_progress")
      return <Loader2 className="h-4 w-4 shrink-0 animate-spin text-cad-accent" />;
    if (state === "failed") return <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />;
    if (state === "skipped") return <Circle className="h-4 w-4 shrink-0 text-cad-muted/50" />;
    return <Circle className="h-4 w-4 shrink-0 text-cad-border" />;
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 py-6">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-cad-border pb-4">
        <div>
          <div className="text-xs text-cad-muted">Processing Pipeline</div>
          <h1 className="mt-0.5 text-lg font-semibold text-cad-text">{selectedProject.name}</h1>
          <div className="mt-1 text-xs text-cad-muted">
            {selectedProject.image_count} photo(s) · {selectedProject.video_count} video(s)
            {latestRecon ? ` · Last updated ${formatTimestamp(latestRecon.created_at)}` : ""}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void refreshProjectData(selectedProject.project_id)}
            className="flex items-center gap-1.5 border border-cad-border bg-cad-panel px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
          >
            <RefreshCw className="h-3.5 w-3.5 text-cad-muted" />
            <span>Refresh</span>
          </button>

          {!anyRunning && (
            <button
              type="button"
              onClick={() => void handleStartOrRetry()}
              disabled={starting || selectedProject.total_files === 0 || !colmapStatus?.available}
              className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated disabled:opacity-40"
            >
              <Play className="h-3.5 w-3.5 text-cad-accent" />
              <span>{latestRecon ? "Re-run Processing" : "Start Processing"}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => navigate(`/projects/${selectedProject.project_id}/results`)}
            className="flex items-center gap-1.5 bg-cad-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover"
          >
            <span>View Results</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {startError && (
        <div className="flex items-start gap-2 border border-red-800/80 bg-red-950/30 p-3 text-xs text-red-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <span>{startError}</span>
        </div>
      )}

      {/* Honest Failure or Coverage Warnings */}
      {latestRecon?.status === "failed" && (
        <div className="border border-red-800/80 bg-red-950/25 p-4 text-xs">
          <div className="flex items-center gap-2 font-semibold text-red-300">
            <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
            <span>3D Reconstruction Could Not Complete</span>
          </div>
          <p className="mt-1.5 text-red-200">
            {latestRecon.error_message ?? "Insufficient matching views across uploaded images."}
          </p>
          <p className="mt-2 text-cad-muted">
            Tip: Use sharp, original-resolution photographs overlapping around all sides under even lighting, avoiding glossy reflections or messaging-app compression.
          </p>
        </div>
      )}

      {latestRecon?.status === "completed" &&
        readiness &&
        (!readiness.suitable_for_dense || readiness.rejected_or_unregistered_photographs > 0) && (
          <div className="border border-amber-700/70 bg-amber-950/20 p-4 text-xs">
            <div className="flex items-center gap-2 font-semibold text-amber-300">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
              <span>Partial Coverage Detected</span>
            </div>
            <p className="mt-1 text-amber-100">
              {readiness.registered_cameras} of {readiness.input_photographs} photograph(s) aligned cleanly, producing {readiness.sparse_point_count.toLocaleString()} sparse 3D points.
            </p>
            {readiness.recommendations.length > 0 && (
              <ul className="mt-2 list-disc space-y-0.5 pl-4 text-cad-muted">
                {readiness.recommendations.map((rec, i) => (
                  <li key={i}>{rec}</li>
                ))}
              </ul>
            )}
          </div>
        )}

      {/* 9-Step Understandable Progress List */}
      <section className="divide-y divide-cad-border border border-cad-border bg-cad-panel">
        {steps.map((step) => (
          <div key={step.stepNumber} className="flex items-start gap-3.5 px-4 py-3.5">
            <div className="mt-0.5">{renderStateIcon(step.state)}</div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-medium text-cad-text">
                  {step.stepNumber}. {step.title}
                </div>
                <span className="text-[11px] capitalize text-cad-muted">
                  {step.state.replace(/_/g, " ")}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-cad-muted">{step.detail}</p>
            </div>
          </div>
        ))}
      </section>

      {/* Collapsible Advanced Diagnostics */}
      <section className="border border-cad-border bg-cad-panel">
        <button
          type="button"
          onClick={() => setDiagnosticsOpen((o) => !o)}
          className="flex w-full items-center justify-between px-4 py-3 text-left text-xs font-medium text-cad-muted hover:text-cad-text"
        >
          <span>Advanced Diagnostics &amp; Engine Logs</span>
          {diagnosticsOpen ? (
            <ChevronUp className="h-4 w-4" />
          ) : (
            <ChevronDown className="h-4 w-4" />
          )}
        </button>

        {diagnosticsOpen && (
          <div className="space-y-4 border-t border-cad-border p-4 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 font-mono text-[11px]">
              <div className="border border-cad-border bg-cad-surface p-2.5">
                <div className="text-cad-muted">COLMAP Engine</div>
                <div className="mt-0.5 text-cad-text">
                  {colmapStatus?.available
                    ? `Available (${colmapStatus.version ?? "CLI"})`
                    : "Unavailable"}
                </div>
              </div>
              <div className="border border-cad-border bg-cad-surface p-2.5">
                <div className="text-cad-muted">Hardware Mode</div>
                <div className="mt-0.5 text-cad-text">
                  {colmapStatus?.gpu_enabled ? "GPU Enabled" : "CPU-only"} (VRAM Cap:{" "}
                  {hybridEngines?.gpu_vram_budget_gb ?? 6} GB)
                </div>
              </div>
              <div className="border border-cad-border bg-cad-surface p-2.5">
                <div className="text-cad-muted">Latest SfM Job</div>
                <div className="mt-0.5 text-cad-text">
                  {latestRecon ? `${shortUuid(latestRecon.job_id)} (${latestRecon.status})` : "None"}
                </div>
              </div>
            </div>

            {latestRecon && (
              <div className="space-y-2">
                <div className="font-semibold text-cad-muted uppercase text-[11px]">
                  COLMAP Stage Logs
                </div>
                {loadingLogs ? (
                  <div className="text-cad-muted">Loading stage logs...</div>
                ) : logs && logs.stages.length > 0 ? (
                  <div className="space-y-2">
                    {logs.stages.map((st) => (
                      <details key={st.stage} className="border border-cad-border bg-cad-bg p-2">
                        <summary className="cursor-pointer font-mono text-[11px] text-cad-text">
                          {st.stage} ({st.line_count} lines)
                        </summary>
                        <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[10px] text-cad-muted">
                          {st.tail}
                        </pre>
                      </details>
                    ))}
                  </div>
                ) : (
                  <div className="text-cad-muted">No stage logs captured yet for this job.</div>
                )}
              </div>
            )}

            <div className="flex justify-end pt-1">
              <Link
                to="/advanced"
                className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
              >
                <Sliders className="h-3.5 w-3.5 text-cad-muted" />
                <span>Open Full Technical Controls</span>
              </Link>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
