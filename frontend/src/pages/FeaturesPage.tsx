import { AlertCircle, CheckCircle2, Play, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { extractApiError } from "../api/client";
import { getFeatureReport } from "../api/features";
import type {
  CoordinateUnit,
  DetectedFeature,
  FeatureRecognitionReportResponse,
} from "../api/types";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp, shortUuid } from "../utils/format";

function formatVec3(vec: number[]): string {
  if (!Array.isArray(vec) || vec.length < 3) return "—";
  return `[${vec.slice(0, 3).map((v) => v.toFixed(3)).join(", ")}]`;
}

function formatDimensions(feature: DetectedFeature): string {
  const entries = Object.entries(feature.dimensions).filter(
    ([, val]) => typeof val === "number" && Number.isFinite(val)
  );
  if (entries.length === 0) return "Unavailable";
  const unitSuffix = feature.units === "unknown" ? " (unknown units)" : ` ${feature.units}`;
  return (
    entries
      .map(([k, val]) => `${k}: ${(val as number).toFixed(4)}`)
      .join(", ") + unitSuffix
  );
}

function labelClassification(value: string | null | undefined): string {
  if (!value) return "Unavailable";
  return value.replace(/_/g, " ");
}

export function FeaturesPage() {
  const {
    selectedProject,
    meshJobs,
    featureJobs,
    triggerFeatureRecognition,
    refreshProjectData,
  } = useWorkbench();

  const completedMeshes = meshJobs.filter((m) => m.status === "completed");
  const activeFeatureJob = featureJobs.find(
    (j) => j.status === "queued" || j.status === "processing"
  );

  const [selectedMeshId, setSelectedMeshId] = useState<string>("");
  const [meshVariant, setMeshVariant] = useState<"optimized" | "raw">("optimized");
  const [units, setUnits] = useState<CoordinateUnit>("unknown");
  const [detectSymmetry, setDetectSymmetry] = useState<boolean>(true);

  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  const [selectedReportJobId, setSelectedReportJobId] = useState<string>("");
  const [report, setReport] = useState<FeatureRecognitionReportResponse | null>(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);

  // Keep selected mesh defaulted to newest completed mesh in project
  useEffect(() => {
    if (completedMeshes.length === 0) {
      setSelectedMeshId("");
      return;
    }
    const stillValid = completedMeshes.some((m) => m.job_id === selectedMeshId);
    if (!stillValid) {
      setSelectedMeshId(completedMeshes[0].job_id);
    }
  }, [completedMeshes, selectedMeshId]);

  // Keep selected report job synced to newest completed feature job
  useEffect(() => {
    const completedFeatures = featureJobs.filter((f) => f.status === "completed");
    if (completedFeatures.length === 0) {
      setSelectedReportJobId("");
      setReport(null);
      setReportError(null);
      return;
    }
    const stillValid = completedFeatures.some((f) => f.job_id === selectedReportJobId);
    if (!stillValid) {
      setSelectedReportJobId(completedFeatures[0].job_id);
    }
  }, [featureJobs, selectedReportJobId]);

  // Load real report JSON when selected completed feature job changes
  useEffect(() => {
    if (!selectedProject || !selectedReportJobId) {
      setReport(null);
      return;
    }
    let cancelled = false;
    setReportLoading(true);
    setReportError(null);

    void getFeatureReport(selectedProject.project_id, selectedReportJobId)
      .then((data) => {
        if (!cancelled) {
          setReport(data);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setReport(null);
          setReportError(extractApiError(err).message);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setReportLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedProject, selectedReportJobId]);

  const handleStart = async () => {
    if (!selectedProject || !selectedMeshId || starting) return;
    setStarting(true);
    setStartError(null);
    try {
      const created = await triggerFeatureRecognition(selectedMeshId, {
        source_mesh_variant: meshVariant,
        units,
        detect_symmetry: detectSymmetry,
      });
      if (created.status === "completed") {
        setSelectedReportJobId(created.job_id);
      }
    } catch (err) {
      setStartError(extractApiError(err).message);
    } finally {
      setStarting(false);
    }
  };

  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project to analyze geometric features and CAD readiness.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between border-b border-cad-border pb-3">
        <div>
          <h1 className="text-sm font-semibold tracking-wide uppercase">Geometric Features</h1>
          <p className="text-xs text-cad-muted">
            Read-only feature detection, surface segmentation, symmetry, and CAD-readiness
            assessment for {selectedProject.name}.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refreshProjectData(selectedProject.project_id)}
          className="flex items-center gap-1.5 border border-cad-border bg-cad-panel px-3 py-1.5 text-xs hover:bg-cad-elevated"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {/* Run Feature Recognition Panel */}
      <section className="border border-cad-border bg-cad-panel p-3">
        <div className="mb-2 text-[11px] font-semibold text-cad-muted uppercase">
          Analyze Completed Mesh
        </div>

        {completedMeshes.length === 0 ? (
          <div className="border border-cad-border bg-cad-surface p-3 text-xs text-cad-muted">
            No completed mesh reconstruction job is available for this project yet. Reconstruct or
            upload a mesh in the Meshes workflow before running feature recognition.
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
            <div className="md:col-span-2">
              <label className="mb-1 block text-[11px] text-cad-muted">Source Mesh Job</label>
              <select
                value={selectedMeshId}
                onChange={(e) => setSelectedMeshId(e.target.value)}
                className="w-full border border-cad-border bg-cad-surface px-2.5 py-1.5 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
              >
                {completedMeshes.map((mesh) => (
                  <option key={mesh.job_id} value={mesh.job_id}>
                    {shortUuid(mesh.job_id)} — {mesh.source_filename} ({mesh.algorithm},{" "}
                    {mesh.quality_report?.triangle_count ?? "?"} tris)
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-cad-muted">Mesh Variant</label>
              <select
                value={meshVariant}
                onChange={(e) => setMeshVariant(e.target.value as "optimized" | "raw")}
                className="w-full border border-cad-border bg-cad-surface px-2.5 py-1.5 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
              >
                <option value="optimized">Optimized Mesh</option>
                <option value="raw">Raw Reconstructed Mesh</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-cad-muted">Known Units</label>
              <select
                value={units}
                onChange={(e) => setUnits(e.target.value as CoordinateUnit)}
                className="w-full border border-cad-border bg-cad-surface px-2.5 py-1.5 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
              >
                <option value="unknown">unknown (uncalibrated)</option>
                <option value="millimeter">millimeter</option>
                <option value="meter">meter</option>
                <option value="inch">inch</option>
              </select>
            </div>

            <div className="flex items-center justify-between gap-3 md:col-span-4">
              <label className="flex items-center gap-2 text-xs text-cad-muted">
                <input
                  type="checkbox"
                  checked={detectSymmetry}
                  onChange={(e) => setDetectSymmetry(e.target.checked)}
                  className="border border-cad-border bg-cad-surface"
                />
                <span>Evaluate bilateral, rotational, and repeated-feature symmetry</span>
              </label>

              <button
                type="button"
                onClick={() => void handleStart()}
                disabled={starting || Boolean(activeFeatureJob) || !selectedMeshId}
                className="flex items-center gap-1.5 bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                <span>
                  {starting
                    ? "Queuing..."
                    : activeFeatureJob
                      ? `Running (${activeFeatureJob.stage})`
                      : "Start Feature Analysis"}
                </span>
              </button>
            </div>
          </div>
        )}

        {startError && (
          <div className="mt-3 flex items-start gap-2 border border-red-800/80 bg-red-950/30 p-2.5 text-xs text-red-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
            <span>{startError}</span>
          </div>
        )}
      </section>

      {/* Feature Jobs Table */}
      <section className="border border-cad-border bg-cad-panel">
        <div className="border-b border-cad-border px-3 py-2 text-xs font-semibold uppercase">
          Feature Recognition Jobs ({featureJobs.length})
        </div>
        {featureJobs.length === 0 ? (
          <div className="p-5 text-center text-xs text-cad-muted">
            No geometric feature recognition jobs recorded for this project yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                  <th className="px-3 py-2 font-medium">Job ID</th>
                  <th className="px-3 py-2 font-medium">Mesh</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Classification</th>
                  <th className="px-3 py-2 font-medium">Features</th>
                  <th className="px-3 py-2 font-medium">CAD Strategy</th>
                  <th className="px-3 py-2 font-medium">Confidence</th>
                  <th className="px-3 py-2 font-medium">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cad-border">
                {featureJobs.map((job) => {
                  const isSelected = job.job_id === selectedReportJobId;
                  return (
                    <tr
                      key={job.job_id}
                      onClick={() => {
                        if (job.status === "completed") {
                          setSelectedReportJobId(job.job_id);
                        }
                      }}
                      className={
                        job.status === "completed"
                          ? `cursor-pointer hover:bg-cad-elevated ${isSelected ? "bg-cad-elevated/80" : ""}`
                          : ""
                      }
                    >
                      <td className="px-3 py-2 font-mono text-[11px]">{shortUuid(job.job_id)}</td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {shortUuid(job.mesh_job_id)} ({job.source_mesh_variant})
                      </td>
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
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {labelClassification(job.geometry_classification)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">{job.feature_count}</td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {labelClassification(job.overall_cad_readiness)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">
                        {typeof job.confidence_score === "number"
                          ? job.confidence_score.toFixed(2)
                          : "—"}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                        {formatTimestamp(job.created_at)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {featureJobs.some((j) => j.status === "failed" && j.error_message) && (
        <section className="border border-red-900/70 bg-red-950/25 p-3 text-xs text-red-200">
          {featureJobs
            .filter((j) => j.status === "failed" && j.error_message)
            .map((j) => (
              <div key={j.job_id}>
                Job {shortUuid(j.job_id)} failed: {j.error_message}
              </div>
            ))}
        </section>
      )}

      {/* Selected Report Inspection */}
      {reportLoading && (
        <div className="border border-cad-border bg-cad-panel p-4 text-xs text-cad-muted">
          Loading geometric feature report...
        </div>
      )}

      {reportError && (
        <div className="border border-red-800/80 bg-red-950/30 p-3 text-xs text-red-200">
          {reportError}
        </div>
      )}

      {report && (
        <div className="space-y-4">
          {/* Summary Grid */}
          <section className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div className="border border-cad-border bg-cad-panel p-3 text-xs">
              <div className="text-[11px] font-semibold text-cad-muted uppercase">
                Geometry & Strategy
              </div>
              <div className="mt-2 space-y-1 font-mono text-[11px]">
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Classification</span>
                  <span>{labelClassification(report.geometry_classification)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">CAD Strategy</span>
                  <span>{labelClassification(report.cad_readiness.overall_readiness)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Confidence</span>
                  <span>{report.cad_readiness.confidence_score.toFixed(2)}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Units</span>
                  <span>{report.units}</span>
                </div>
              </div>
            </div>

            <div className="border border-cad-border bg-cad-panel p-3 text-xs">
              <div className="text-[11px] font-semibold text-cad-muted uppercase">
                Surface Coverage
              </div>
              <div className="mt-2 space-y-1 font-mono text-[11px]">
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Planar / Cyl / Sph</span>
                  <span>
                    {(report.surface_characteristics.planar_area_ratio * 100).toFixed(0)}% /{" "}
                    {(report.surface_characteristics.cylindrical_area_ratio * 100).toFixed(0)}% /{" "}
                    {(report.surface_characteristics.spherical_area_ratio * 100).toFixed(0)}%
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Curved / Irregular</span>
                  <span>
                    {(report.surface_characteristics.curved_area_ratio * 100).toFixed(0)}% /{" "}
                    {(report.surface_characteristics.irregular_area_ratio * 100).toFixed(0)}%
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Sharp Edges</span>
                  <span>{report.surface_characteristics.sharp_edge_count}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Watertight</span>
                  <span>
                    {report.surface_characteristics.is_watertight
                      ? "Yes"
                      : `No (${report.surface_characteristics.boundary_loop_count} loops)`}
                  </span>
                </div>
              </div>
            </div>

            <div className="border border-cad-border bg-cad-panel p-3 text-xs">
              <div className="text-[11px] font-semibold text-cad-muted uppercase">
                Provenance & Frame
              </div>
              <div className="mt-2 space-y-1 font-mono text-[11px]">
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Mesh Job</span>
                  <span>
                    {shortUuid(report.mesh_job_id)} ({report.provenance?.mesh_algorithm ?? "—"})
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Point Cloud</span>
                  <span>
                    {report.provenance?.source_pointcloud_job_id
                      ? shortUuid(report.provenance.source_pointcloud_job_id)
                      : report.provenance?.source_filename ?? "Unavailable"}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">Source Preserved</span>
                  <span className="text-emerald-400">
                    {report.coordinate_system_preserved && !report.source_mesh_modified
                      ? "Unmodified"
                      : "Check"}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-cad-muted">BBox Extent</span>
                  <span>{formatVec3(report.bounding_box.extent)}</span>
                </div>
              </div>
            </div>
          </section>

          {/* Warnings & Limitations */}
          {(report.mesh_quality_warnings.length > 0 ||
            report.cad_readiness.limitations.length > 0) && (
            <section className="border border-amber-800/70 bg-amber-950/20 p-3 text-xs text-amber-200">
              <div className="mb-1.5 font-semibold uppercase">
                Quality Warnings & Limitations
              </div>
              <ul className="list-disc space-y-1 pl-4 text-[11px]">
                {report.mesh_quality_warnings.map((w, idx) => (
                  <li key={`mq-${idx}`}>{w}</li>
                ))}
                {report.cad_readiness.limitations.map((lim, idx) => (
                  <li key={`lim-${idx}`}>{lim}</li>
                ))}
              </ul>
            </section>
          )}

          {/* Detected Features Table */}
          <section className="border border-cad-border bg-cad-panel">
            <div className="flex items-center justify-between border-b border-cad-border px-3 py-2 text-xs">
              <span className="font-semibold uppercase">
                Detected Features ({report.features.length})
              </span>
              <span className="font-mono text-[11px] text-cad-muted">
                {report.coordinate_system.units_note}
              </span>
            </div>

            {report.features.length === 0 ? (
              <div className="p-5 text-xs text-cad-muted">
                No geometric primitives or surface features met confidence thresholds on this mesh.
                Downstream fallback: {labelClassification(report.cad_readiness.overall_readiness)}.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                      <th className="px-3 py-2 font-medium">Type</th>
                      <th className="px-3 py-2 font-medium">Evidence / Origin</th>
                      <th className="px-3 py-2 font-medium">Dimensions</th>
                      <th className="px-3 py-2 font-medium">Position / Orientation</th>
                      <th className="px-3 py-2 font-medium">Fit Error</th>
                      <th className="px-3 py-2 font-medium">Confidence</th>
                      <th className="px-3 py-2 font-medium">Warnings</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-cad-border">
                    {report.features.map((feat) => (
                      <tr key={feat.feature_id}>
                        <td className="px-3 py-2 font-mono text-[11px] font-medium">
                          {feat.feature_type}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px]">
                          <span
                            className={
                              feat.evidence_classification === "measured"
                                ? "text-emerald-400"
                                : feat.evidence_classification === "inferred"
                                  ? "text-amber-400"
                                  : "text-cad-muted"
                            }
                          >
                            {feat.evidence_classification}
                          </span>
                          <div className="text-[10px] text-cad-muted">
                            {feat.geometry_origin} · {feat.supporting_face_count} faces
                          </div>
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px]">
                          {formatDimensions(feat)}
                        </td>
                        <td className="px-3 py-2 font-mono text-[10px] text-cad-muted">
                          <div>pos: {formatVec3(feat.position)}</div>
                          <div>dir: {formatVec3(feat.orientation)}</div>
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px]">
                          {feat.fitting_error.toFixed(5)}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px]">
                          {(feat.confidence_score * 100).toFixed(0)}%
                        </td>
                        <td className="px-3 py-2 text-[11px] text-cad-muted">
                          {feat.warnings.length > 0 ? feat.warnings.join(" ") : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Regions & Symmetry */}
          <section className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <div className="border border-cad-border bg-cad-panel p-3 text-xs">
              <div className="mb-2 font-semibold uppercase">
                Segmented Regions ({report.regions.length})
              </div>
              {report.regions.length === 0 ? (
                <div className="text-cad-muted">No region segments available.</div>
              ) : (
                <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                  {report.regions.map((reg) => (
                    <div
                      key={reg.region_id}
                      className="border border-cad-border bg-cad-surface px-2.5 py-1.5 text-[11px]"
                    >
                      <div className="flex items-center justify-between font-mono">
                        <span>
                          {reg.region_id} · {reg.region_kind}
                        </span>
                        <span className={reg.uncertain ? "text-amber-400" : "text-emerald-400"}>
                          {reg.evidence_classification}
                          {reg.uncertain ? " (uncertain)" : ""}
                        </span>
                      </div>
                      <div className="mt-0.5 font-mono text-[10px] text-cad-muted">
                        faces: {reg.face_count} · area: {reg.surface_area.toFixed(4)}
                      </div>
                      {reg.notes.length > 0 && (
                        <div className="mt-0.5 text-[10px] text-cad-muted">
                          {reg.notes.join(" ")}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="border border-cad-border bg-cad-panel p-3 text-xs">
              <div className="mb-2 font-semibold uppercase">Symmetry & CAD Readiness Checks</div>
              <div className="space-y-2 text-[11px]">
                {report.symmetry_findings.map((sym, idx) => (
                  <div key={idx} className="border border-cad-border bg-cad-surface px-2.5 py-1.5">
                    <div className="flex justify-between font-mono">
                      <span>{sym.symmetry_type}</span>
                      <span>
                        conf: {(sym.confidence_score * 100).toFixed(0)}% (
                        {sym.evidence_classification})
                      </span>
                    </div>
                    {sym.limitations.length > 0 && (
                      <div className="mt-0.5 text-[10px] text-cad-muted">
                        {sym.limitations.join(" ")}
                      </div>
                    )}
                  </div>
                ))}

                <div className="border border-cad-border bg-cad-surface px-2.5 py-2 font-mono text-[10px]">
                  <div className="mb-1 flex items-center gap-1.5 text-[11px] font-sans font-medium text-cad-text">
                    <CheckCircle2 className="h-3.5 w-3.5 text-cad-accent" />
                    <span>Downstream Feasibility Gates</span>
                  </div>
                  <div>
                    Parametric: {String(report.cad_readiness.parametric_primitives_feasible)} ·
                    Hybrid: {String(report.cad_readiness.hybrid_cad_feasible)} · NURBS:{" "}
                    {String(report.cad_readiness.freeform_nurbs_feasible)} · Fallback:{" "}
                    {String(report.cad_readiness.mesh_fallback_recommended)}
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
