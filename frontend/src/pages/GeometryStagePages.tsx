import { AlertCircle, Box, Download, Move3d, Play, Upload } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { extractApiError } from "../api/client";
import { createMeshFromPointCloudJob, getMeshFileUrl } from "../api/meshes";
import { getPointCloudFileUrl, processPointCloudFile } from "../api/pointclouds";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp, shortUuid } from "../utils/format";

export { FeaturesPage } from "./FeaturesPage";

export function PointCloudsPage() {
  const {
    selectedProject,
    pointCloudJobs,
    refreshProjectData,
    setSelectedArtifactId,
  } = useWorkbench();
  const navigate = useNavigate();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project to view or process Open3D point clouds.
      </div>
    );
  }

  const handleUploadPointCloud = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await processPointCloudFile(selectedProject.project_id, selectedFile, {
        enable_voxel_downsampling: true,
        voxel_size: 0.01,
        enable_statistical_outlier_removal: true,
        estimate_normals: true,
      });
      setSelectedFile(null);
      await refreshProjectData(selectedProject.project_id);
    } catch (err) {
      setError(extractApiError(err).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="border-b border-cad-border pb-3">
        <h1 className="text-sm font-semibold tracking-wide uppercase">Point Clouds (Open3D)</h1>
        <p className="text-xs text-cad-muted">
          Filtered point clouds, outlier removal, and normal estimation jobs for{" "}
          {selectedProject.name}.
        </p>
      </div>

      {/* Upload & Process PLY/PCD/XYZ Form */}
      <form
        onSubmit={(e) => void handleUploadPointCloud(e)}
        className="flex flex-wrap items-center justify-between gap-3 border border-cad-border bg-cad-panel p-3 text-xs"
      >
        <div className="flex items-center gap-2">
          <Upload className="h-3.5 w-3.5 text-cad-accent" />
          <span className="font-medium">Process Point Cloud (PLY, PCD, XYZ):</span>
          <input
            type="file"
            accept=".ply,.pcd,.xyz"
            onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
            className="text-xs text-cad-muted file:mr-2 file:border file:border-cad-border file:bg-cad-surface file:px-2 file:py-1 file:text-xs file:text-cad-text"
          />
        </div>
        <button
          type="submit"
          disabled={!selectedFile || submitting}
          className="flex items-center gap-1.5 bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" />
          <span>{submitting ? "Processing..." : "Process Point Cloud"}</span>
        </button>
      </form>

      {error && (
        <div className="flex items-start gap-2 border border-red-800/80 bg-red-950/30 p-3 text-xs text-red-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <span>{error}</span>
        </div>
      )}

      <div className="border border-cad-border bg-cad-panel">
        <div className="border-b border-cad-border px-3 py-2 text-xs font-semibold uppercase">
          Point-Cloud Jobs ({pointCloudJobs.length})
        </div>
        {pointCloudJobs.length === 0 ? (
          <div className="p-6 text-center text-xs text-cad-muted">
            No point-cloud processing jobs recorded for this project yet. Upload a PLY/PCD/XYZ point
            cloud above to filter outliers and estimate normals.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                  <th className="px-3 py-2 font-medium">Job ID</th>
                  <th className="px-3 py-2 font-medium">Input File</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">In / Out Points</th>
                  <th className="px-3 py-2 font-medium">Normals</th>
                  <th className="px-3 py-2 font-medium">Created</th>
                  <th className="px-3 py-2 text-right font-medium">Artifacts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cad-border">
                {pointCloudJobs.map((job) => (
                  <tr key={job.job_id}>
                    <td className="px-3 py-2 font-mono text-[11px]">{shortUuid(job.job_id)}</td>
                    <td className="px-3 py-2">{job.original_filename}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{job.status}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.input_stats?.point_count ?? "—"} / {job.output_stats?.point_count ?? "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.normals_estimated ? "Estimated" : "No"}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                      {formatTimestamp(job.created_at)}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {job.status === "completed" && job.output_relative_path ? (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedArtifactId(`pcd-${job.job_id}`);
                              navigate("/");
                            }}
                            className="inline-flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] hover:bg-cad-elevated"
                          >
                            <Move3d className="h-3 w-3 text-cad-accent" />
                            <span>View 3D</span>
                          </button>
                          <a
                            href={getPointCloudFileUrl(selectedProject.project_id, job.job_id)}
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
      </div>
    </div>
  );
}

export function MeshesPage() {
  const {
    selectedProject,
    pointCloudJobs,
    meshJobs,
    refreshProjectData,
    setSelectedArtifactId,
  } = useWorkbench();
  const navigate = useNavigate();

  const completedPcds = pointCloudJobs.filter((p) => p.status === "completed");
  const [sourcePcdId, setSourcePcdId] = useState<string>(completedPcds[0]?.job_id ?? "");
  const [algorithm, setAlgorithm] = useState<"poisson" | "ball_pivoting" | "alpha_shape">(
    "poisson"
  );
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project to view or reconstruct meshes.
      </div>
    );
  }

  const effectivePcdId = completedPcds.some((p) => p.job_id === sourcePcdId)
    ? sourcePcdId
    : completedPcds[0]?.job_id ?? "";

  const handleCreateMesh = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!effectivePcdId || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      await createMeshFromPointCloudJob(selectedProject.project_id, effectivePcdId, algorithm);
      await refreshProjectData(selectedProject.project_id);
    } catch (err) {
      setError(extractApiError(err).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="border-b border-cad-border pb-3">
        <h1 className="text-sm font-semibold tracking-wide uppercase">Meshes</h1>
        <p className="text-xs text-cad-muted">
          Surface reconstruction, topological checks, and CAD strategy profiles for{" "}
          {selectedProject.name}.
        </p>
      </div>

      {/* Mesh Reconstruction Launcher */}
      <form
        onSubmit={(e) => void handleCreateMesh(e)}
        className="flex flex-wrap items-center justify-between gap-3 border border-cad-border bg-cad-panel p-3 text-xs"
      >
        <div className="flex flex-wrap items-center gap-2">
          <Box className="h-3.5 w-3.5 text-cad-accent" />
          <span className="font-medium">Reconstruct Mesh from Point Cloud:</span>
          {completedPcds.length > 0 ? (
            <>
              <select
                value={effectivePcdId}
                onChange={(e) => setSourcePcdId(e.target.value)}
                className="border border-cad-border bg-cad-surface px-2 py-1 text-xs text-cad-text"
              >
                {completedPcds.map((p) => (
                  <option key={p.job_id} value={p.job_id}>
                    {shortUuid(p.job_id)} — {p.original_filename} ({p.output_stats?.point_count ?? "?"} pts)
                  </option>
                ))}
              </select>
              <select
                value={algorithm}
                onChange={(e) =>
                  setAlgorithm(e.target.value as "poisson" | "ball_pivoting" | "alpha_shape")
                }
                className="border border-cad-border bg-cad-surface px-2 py-1 text-xs text-cad-text"
              >
                <option value="poisson">Poisson</option>
                <option value="ball_pivoting">Ball Pivoting</option>
                <option value="alpha_shape">Alpha Shape</option>
              </select>
            </>
          ) : (
            <span className="text-cad-muted">No completed Step 7 point-cloud job available yet.</span>
          )}
        </div>
        <button
          type="submit"
          disabled={!effectivePcdId || submitting}
          className="flex items-center gap-1.5 bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" />
          <span>{submitting ? "Reconstructing..." : "Reconstruct Mesh"}</span>
        </button>
      </form>

      {error && (
        <div className="flex items-start gap-2 border border-red-800/80 bg-red-950/30 p-3 text-xs text-red-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
          <span>{error}</span>
        </div>
      )}

      <div className="border border-cad-border bg-cad-panel">
        <div className="border-b border-cad-border px-3 py-2 text-xs font-semibold uppercase">
          Mesh Jobs ({meshJobs.length})
        </div>
        {meshJobs.length === 0 ? (
          <div className="p-6 text-center text-xs text-cad-muted">
            No mesh reconstruction jobs recorded for this project yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                  <th className="px-3 py-2 font-medium">Job ID</th>
                  <th className="px-3 py-2 font-medium">Algorithm</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Triangles</th>
                  <th className="px-3 py-2 font-medium">Watertight</th>
                  <th className="px-3 py-2 font-medium">CAD Strategy</th>
                  <th className="px-3 py-2 text-right font-medium">Artifacts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cad-border">
                {meshJobs.map((job) => (
                  <tr key={job.job_id}>
                    <td className="px-3 py-2 font-mono text-[11px]">{shortUuid(job.job_id)}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{job.algorithm}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{job.status}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.quality_report?.triangle_count ?? "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.quality_report ? (job.quality_report.is_watertight ? "Yes" : "No") : "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-[11px]">
                      {job.geometry_profile?.recommended_cad_strategy ?? "—"}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {job.status === "completed" ? (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedArtifactId(`mesh-opt-${job.job_id}`);
                              navigate("/");
                            }}
                            className="inline-flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] hover:bg-cad-elevated"
                          >
                            <Move3d className="h-3 w-3 text-cad-accent" />
                            <span>View Opt</span>
                          </button>
                          {job.preview_glb_relative_path && (
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedArtifactId(`mesh-glb-${job.job_id}`);
                                navigate("/");
                              }}
                              className="inline-flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] hover:bg-cad-elevated"
                            >
                              <span>GLB</span>
                            </button>
                          )}
                          <a
                            href={getMeshFileUrl(selectedProject.project_id, job.job_id, "optimized")}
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
      </div>
    </div>
  );
}

export function PlannedStagePage({
  title,
  description,
  stepLabel,
}: {
  title: string;
  description: string;
  stepLabel: string;
}) {
  return (
    <div className="space-y-4">
      <div className="border-b border-cad-border pb-3">
        <h1 className="text-sm font-semibold tracking-wide uppercase">{title}</h1>
        <p className="text-xs text-cad-muted">{description}</p>
      </div>
      <div className="border border-cad-border bg-cad-panel p-6 text-xs text-cad-muted">
        <div className="font-semibold text-cad-text">{stepLabel}</div>
        <p className="mt-1">
          This stage has not generated CAD or STEP output yet and is scheduled for Step 11+.
        </p>
      </div>
    </div>
  );
}
