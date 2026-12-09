import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp, shortUuid } from "../utils/format";

export function PointCloudsPage() {
  const { selectedProject, pointCloudJobs } = useWorkbench();
  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project to view Open3D point-cloud processing jobs.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="border-b border-cad-border pb-3">
        <h1 className="text-sm font-semibold tracking-wide uppercase">Point Clouds (Open3D)</h1>
        <p className="text-xs text-cad-muted">
          Filtered point clouds, outlier removal, and normal estimation jobs for {selectedProject.name}.
        </p>
      </div>

      <div className="border border-cad-border bg-cad-panel">
        <div className="border-b border-cad-border px-3 py-2 text-xs font-semibold uppercase">
          Point-Cloud Jobs ({pointCloudJobs.length})
        </div>
        {pointCloudJobs.length === 0 ? (
          <div className="p-6 text-center text-xs text-cad-muted">
            No point-cloud processing jobs recorded for this project yet.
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
  const { selectedProject, meshJobs } = useWorkbench();
  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project to view reconstructed mesh jobs.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="border-b border-cad-border pb-3">
        <h1 className="text-sm font-semibold tracking-wide uppercase">Meshes</h1>
        <p className="text-xs text-cad-muted">
          Surface reconstruction, topological checks, and CAD strategy profiles for{" "}
          {selectedProject.name}.
        </p>
      </div>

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

export { FeaturesPage } from "./FeaturesPage";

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
          This stage is scheduled for subsequent implementation steps and has no active backend CAD
          export endpoint in Step 10.
        </p>
      </div>
    </div>
  );
}
