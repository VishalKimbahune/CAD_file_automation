import { FolderPlus, Image as ImageIcon, Move3d, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useWorkbench } from "../context/WorkbenchContext";
import { PhotoGallery } from "../components/workspace/PhotoGallery";
import { PipelineStepper } from "../components/workspace/PipelineStepper";
import { UploadWorkspace } from "../components/workspace/UploadWorkspace";
import { Viewport3D } from "../components/workspace/Viewport3D";

export function WorkbenchPage() {
  const { selectedProject, createNewProject, uploads } = useWorkbench();
  const [centerMode, setCenterMode] = useState<"viewport" | "gallery" | "upload">("viewport");
  const [quickProjectName, setQuickProjectName] = useState("");
  const [creating, setCreating] = useState(false);

  const imageCount = uploads.filter((u) => u.media_type === "image").length;

  const handleQuickCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (creating) return;
    setCreating(true);
    try {
      await createNewProject({
        name: quickProjectName.trim() || undefined,
      });
      setQuickProjectName("");
    } finally {
      setCreating(false);
    }
  };

  if (!selectedProject) {
    return (
      <div className="space-y-4">
        <div className="border border-cad-border bg-cad-panel p-6 text-center">
          <h2 className="text-sm font-semibold text-cad-text">No Active Project</h2>
          <p className="mt-1 text-xs text-cad-muted">
            Create a CAD reconstruction project to upload multi-view photographs, run COLMAP SfM,
            and inspect real 3D point clouds and meshes.
          </p>
          <form
            onSubmit={(e) => void handleQuickCreate(e)}
            className="mx-auto mt-4 flex max-w-md items-center gap-2"
          >
            <input
              type="text"
              value={quickProjectName}
              onChange={(e) => setQuickProjectName(e.target.value)}
              placeholder="Project name (e.g. Mechanical Bracket)"
              className="flex-1 border border-cad-border bg-cad-surface px-2.5 py-1.5 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
            />
            <button
              type="submit"
              disabled={creating}
              className="flex items-center gap-1.5 bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
            >
              <FolderPlus className="h-3.5 w-3.5" />
              <span>{creating ? "Creating..." : "Create Project"}</span>
            </button>
          </form>
        </div>
        <Viewport3D heightClass="h-[460px]" />
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      {/* Top 8-Stage Pipeline Stepper */}
      <PipelineStepper
        onSelectStageView={(stageNumber) => {
          if (stageNumber === 1) {
            setCenterMode("gallery");
          } else if (stageNumber >= 2 && stageNumber <= 5) {
            setCenterMode("viewport");
          }
        }}
      />

      {/* Central Workspace Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cad-border pb-2">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setCenterMode("viewport")}
            className={`flex items-center gap-1.5 border px-3 py-1 text-xs ${
              centerMode === "viewport"
                ? "border-cad-accent bg-cad-elevated font-medium text-cad-text"
                : "border-cad-border bg-cad-panel text-cad-muted hover:text-cad-text"
            }`}
          >
            <Move3d className="h-3.5 w-3.5" />
            <span>3D Geometry Viewport</span>
          </button>
          <button
            type="button"
            onClick={() => setCenterMode("gallery")}
            className={`flex items-center gap-1.5 border px-3 py-1 text-xs ${
              centerMode === "gallery"
                ? "border-cad-accent bg-cad-elevated font-medium text-cad-text"
                : "border-cad-border bg-cad-panel text-cad-muted hover:text-cad-text"
            }`}
          >
            <ImageIcon className="h-3.5 w-3.5" />
            <span>Photograph Gallery ({imageCount})</span>
          </button>
          <button
            type="button"
            onClick={() => setCenterMode("upload")}
            className={`flex items-center gap-1.5 border px-3 py-1 text-xs ${
              centerMode === "upload"
                ? "border-cad-accent bg-cad-elevated font-medium text-cad-text"
                : "border-cad-border bg-cad-panel text-cad-muted hover:text-cad-text"
            }`}
          >
            <Upload className="h-3.5 w-3.5" />
            <span>Upload Media ({selectedProject.total_files})</span>
          </button>
        </div>

        <div className="flex items-center gap-2 text-[11px] font-mono text-cad-muted">
          <Link
            to="/advanced/reconstruction"
            className="border border-cad-border bg-cad-panel px-2.5 py-1 text-cad-text hover:bg-cad-elevated"
          >
            Run COLMAP SfM
          </Link>
          <Link
            to="/advanced/features"
            className="border border-cad-border bg-cad-panel px-2.5 py-1 text-cad-text hover:bg-cad-elevated"
          >
            Feature Analysis
          </Link>
        </div>
      </div>

      {/* Largest Central View Area */}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {centerMode === "viewport" && <Viewport3D heightClass="h-[calc(100vh-270px)] min-h-[440px]" />}
        {centerMode === "gallery" && <PhotoGallery />}
        {centerMode === "upload" && <UploadWorkspace mediaFilter="all" hideViewportTabs />}
      </div>
    </div>
  );
}
