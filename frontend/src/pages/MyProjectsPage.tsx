import { ArrowRight, FolderOpen, Plus, RefreshCw } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp } from "../utils/format";

export function MyProjectsPage() {
  const { projects, projectsLoading, selectProject, refreshProjects } = useWorkbench();
  const navigate = useNavigate();

  const handleOpen = async (projectId: string, destination: "results" | "process") => {
    await selectProject(projectId);
    navigate(`/projects/${projectId}/${destination}`);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6 py-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-cad-border pb-4">
        <div>
          <h1 className="text-lg font-semibold text-cad-text">My Projects</h1>
          <p className="mt-0.5 text-xs text-cad-muted">
            Select a project to view its uploaded media, processing status, 3D model, and downloads.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void refreshProjects()}
            className="flex items-center gap-1.5 border border-cad-border bg-cad-panel px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
          >
            <RefreshCw className="h-3.5 w-3.5 text-cad-muted" />
            <span>Refresh</span>
          </button>
          <Link
            to="/create"
            className="flex items-center gap-1.5 bg-cad-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Create New</span>
          </Link>
        </div>
      </div>

      {projectsLoading ? (
        <div className="border border-cad-border bg-cad-panel p-8 text-center text-xs text-cad-muted">
          Loading projects...
        </div>
      ) : projects.length === 0 ? (
        <div className="border border-cad-border bg-cad-panel p-10 text-center">
          <FolderOpen className="mx-auto mb-2.5 h-7 w-7 text-cad-muted" />
          <div className="text-sm font-medium text-cad-text">No projects yet</div>
          <p className="mt-1 text-xs text-cad-muted">
            Upload photographs or a video to start converting objects or rooms into 3D CAD models.
          </p>
          <Link
            to="/create"
            className="mt-4 inline-flex items-center gap-1.5 bg-cad-accent px-4 py-2 text-xs font-medium text-white hover:bg-cad-accentHover"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Create New Project</span>
          </Link>
        </div>
      ) : (
        <div className="divide-y divide-cad-border border border-cad-border bg-cad-panel">
          {projects.map((proj) => (
            <div
              key={proj.project_id}
              className="flex flex-wrap items-center justify-between gap-4 p-4 transition-colors hover:bg-cad-surface/50"
            >
              <div className="min-w-0 space-y-1">
                <div className="text-sm font-medium text-cad-text">{proj.name}</div>
                {proj.description && (
                  <div className="text-xs text-cad-muted">{proj.description}</div>
                )}
                <div className="flex flex-wrap items-center gap-3 text-xs text-cad-muted">
                  <span>{proj.image_count} photo(s)</span>
                  <span>·</span>
                  <span>{proj.video_count} video(s)</span>
                  <span>·</span>
                  <span>Created {formatTimestamp(proj.created_at)}</span>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleOpen(proj.project_id, "process")}
                  className="border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
                >
                  Processing
                </button>
                <button
                  type="button"
                  onClick={() => void handleOpen(proj.project_id, "results")}
                  className="flex items-center gap-1.5 bg-cad-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover"
                >
                  <span>Results</span>
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
