import { FolderOpen, Plus } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { extractApiError } from "../api/client";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatTimestamp, shortUuid } from "../utils/format";

export function ProjectsPage() {
  const {
    projects,
    projectsLoading,
    selectedProject,
    selectProject,
    createNewProject,
    refreshProjects,
  } = useWorkbench();
  const navigate = useNavigate();

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await createNewProject({
        name: name.trim() || undefined,
        description: description.trim() || undefined,
      });
      setName("");
      setDescription("");
    } catch (err) {
      setError(extractApiError(err).message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenProject = async (projectId: string) => {
    await selectProject(projectId);
    navigate("/");
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between border-b border-cad-border pb-3">
        <div>
          <h1 className="text-sm font-semibold tracking-wide text-cad-text uppercase">
            Projects
          </h1>
          <p className="text-xs text-cad-muted">
            Create and open isolated project workspaces for media upload and 3D reconstruction.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refreshProjects()}
          className="border border-cad-border bg-cad-panel px-3 py-1.5 text-xs hover:bg-cad-elevated"
        >
          Refresh
        </button>
      </div>

      <section className="border border-cad-border bg-cad-panel p-4">
        <div className="mb-3 flex items-center gap-2 text-xs font-semibold text-cad-muted uppercase">
          <Plus className="h-3.5 w-3.5 text-cad-accent" />
          <span>Create New Project</span>
        </div>

        <form onSubmit={handleCreate} className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={120}
            placeholder="Project name (optional)"
            className="border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text placeholder:text-cad-muted focus:border-cad-accent focus:outline-none"
          />
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            maxLength={1000}
            placeholder="Description (optional)"
            className="border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text placeholder:text-cad-muted focus:border-cad-accent focus:outline-none"
          />
          <button
            type="submit"
            disabled={submitting}
            className="bg-cad-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
          >
            {submitting ? "Creating..." : "Create Project"}
          </button>
        </form>

        {error && (
          <div className="mt-3 border border-red-800/80 bg-red-950/30 p-2 text-xs text-red-300">
            {error}
          </div>
        )}
      </section>

      <section className="border border-cad-border bg-cad-panel">
        <div className="border-b border-cad-border px-3 py-2 text-xs font-semibold uppercase">
          Existing Projects ({projects.length})
        </div>

        {projectsLoading ? (
          <div className="p-4 text-xs text-cad-muted">Loading projects...</div>
        ) : projects.length === 0 ? (
          <div className="p-6 text-center text-xs text-cad-muted">
            No projects created yet. Create a project above to start uploading images and videos.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                  <th className="px-3 py-2 font-medium">Name</th>
                  <th className="px-3 py-2 font-medium">ID</th>
                  <th className="px-3 py-2 font-medium">Images</th>
                  <th className="px-3 py-2 font-medium">Videos</th>
                  <th className="px-3 py-2 font-medium">Created</th>
                  <th className="px-3 py-2 text-right font-medium">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-cad-border">
                {projects.map((proj) => {
                  const isActive = selectedProject?.project_id === proj.project_id;
                  return (
                    <tr
                      key={proj.project_id}
                      className={isActive ? "bg-cad-elevated/70" : "hover:bg-cad-surface/60"}
                    >
                      <td className="px-3 py-2">
                        <div className="font-medium text-cad-text">{proj.name}</div>
                        {proj.description && (
                          <div className="text-[11px] text-cad-muted">{proj.description}</div>
                        )}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                        {shortUuid(proj.project_id)}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px]">{proj.image_count}</td>
                      <td className="px-3 py-2 font-mono text-[11px]">{proj.video_count}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                        {formatTimestamp(proj.created_at)}
                      </td>
                      <td className="px-3 py-2 text-right">
                        <button
                          type="button"
                          onClick={() => void handleOpenProject(proj.project_id)}
                          className="inline-flex items-center gap-1 border border-cad-border bg-cad-surface px-2.5 py-1 text-[11px] text-cad-text hover:bg-cad-elevated"
                        >
                          <FolderOpen className="h-3 w-3" />
                          <span>{isActive ? "Open Uploader" : "Open"}</span>
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
