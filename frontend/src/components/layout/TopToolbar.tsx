import { Box, Download, Maximize2, RefreshCw, Settings } from "lucide-react";
import { useState } from "react";
import type { DisplayMode } from "../../api/types";
import { useWorkbench } from "../../context/WorkbenchContext";
import { shortUuid } from "../../utils/format";
import { SettingsModal } from "./SettingsModal";

export function TopToolbar() {
  const {
    backendConnected,
    backendChecking,
    health,
    colmapStatus,
    projects,
    selectedProject,
    selectProject,
    refreshSystemStatus,
    availableArtifacts,
    selectedArtifactId,
    selectedArtifact,
    setSelectedArtifactId,
    displayMode,
    setDisplayMode,
    triggerFitToObject,
  } = useWorkbench();
  const [settingsOpen, setSettingsOpen] = useState(false);

  return (
    <>
      <header className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-cad-border bg-cad-panel px-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex shrink-0 items-center gap-2">
            <Box className="h-4 w-4 text-cad-accent" />
            <span className="text-xs font-semibold tracking-wider text-cad-text uppercase">
              CAD File Automation
            </span>
          </div>

          <span className="h-4 w-px bg-cad-border" />

          {/* Project Selection */}
          <div className="flex items-center gap-1.5 text-xs">
            <span className="text-cad-muted">Project:</span>
            {projects.length > 0 ? (
              <select
                value={selectedProject?.project_id ?? ""}
                onChange={(e) => {
                  if (e.target.value) void selectProject(e.target.value);
                }}
                aria-label="Active Project"
                className="max-w-[180px] border border-cad-border bg-cad-surface px-2 py-1 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
              >
                {projects.map((p) => (
                  <option key={p.project_id} value={p.project_id}>
                    {p.name} ({shortUuid(p.project_id)})
                  </option>
                ))}
              </select>
            ) : (
              <span className="border border-cad-border bg-cad-surface px-2 py-0.5 font-mono text-xs text-cad-muted">
                No project
              </span>
            )}
          </div>

          <span className="hidden h-4 w-px bg-cad-border md:inline-block" />

          {/* Artifact Selection */}
          <div className="hidden items-center gap-1.5 text-xs md:flex">
            <span className="text-cad-muted">Artifact:</span>
            {availableArtifacts.length > 0 ? (
              <select
                value={selectedArtifactId ?? ""}
                onChange={(e) => setSelectedArtifactId(e.target.value || null)}
                aria-label="Active 3D Artifact"
                className="max-w-[260px] border border-cad-border bg-cad-surface px-2 py-1 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
              >
                {availableArtifacts.map((art) => (
                  <option key={art.id} value={art.id}>
                    {art.label}
                  </option>
                ))}
              </select>
            ) : (
              <span className="border border-cad-border bg-cad-surface px-2 py-0.5 font-mono text-[11px] text-cad-muted">
                None generated
              </span>
            )}
          </div>

          {/* Display Mode & Viewport Fit */}
          <div className="hidden items-center gap-1 lg:flex">
            <div className="flex border border-cad-border bg-cad-surface text-[11px]">
              {(["shaded", "wireframe", "points"] as DisplayMode[]).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setDisplayMode(mode)}
                  className={`px-2 py-1 capitalize ${
                    displayMode === mode
                      ? "bg-cad-accent text-white"
                      : "text-cad-muted hover:text-cad-text"
                  }`}
                >
                  {mode}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={triggerFitToObject}
              disabled={!selectedArtifact}
              title="Fit view to selected object"
              className="border border-cad-border bg-cad-surface px-2 py-1 text-[11px] text-cad-text hover:bg-cad-elevated disabled:opacity-40"
            >
              <Maximize2 className="h-3 w-3" />
            </button>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {/* Export / Download Active Artifact */}
          {selectedArtifact ? (
            <a
              href={selectedArtifact.downloadUrl}
              download
              title={`Download ${selectedArtifact.label}`}
              className="flex items-center gap-1 border border-cad-border bg-cad-surface px-2.5 py-1 text-xs text-cad-text hover:bg-cad-elevated"
            >
              <Download className="h-3.5 w-3.5 text-cad-accent" />
              <span className="hidden sm:inline">Export {selectedArtifact.format.toUpperCase()}</span>
            </a>
          ) : (
            <span
              title="No 3D artifact available to export"
              className="hidden items-center gap-1 border border-cad-border bg-cad-surface px-2 py-1 text-xs text-cad-muted opacity-50 sm:flex"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export</span>
            </span>
          )}

          <div
            className="hidden items-center gap-1.5 border border-cad-border bg-cad-surface px-2 py-1 text-xs xl:flex"
            title={colmapStatus?.detail ?? "COLMAP status"}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                backendChecking && !colmapStatus
                  ? "bg-blue-400"
                  : colmapStatus?.available
                    ? "bg-emerald-500"
                    : "bg-amber-500"
              }`}
            />
            <span className="font-mono text-cad-muted">
              COLMAP{" "}
              {backendChecking && !colmapStatus
                ? "Checking..."
                : colmapStatus?.available
                  ? colmapStatus.version ?? "Ready"
                  : "Unavailable"}
            </span>
          </div>

          <div className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-2 py-1 text-xs">
            <span
              className={`h-2 w-2 rounded-full ${
                backendChecking
                  ? "bg-blue-400"
                  : backendConnected
                    ? "bg-emerald-500"
                    : "bg-red-500"
              }`}
            />
            <span className="font-mono">
              {backendChecking
                ? "Checking..."
                : backendConnected
                  ? `API v${health?.version ?? "0.1.0"}`
                  : "Backend Offline"}
            </span>
            <button
              type="button"
              onClick={() => void refreshSystemStatus()}
              title="Refresh backend status"
              className="ml-0.5 text-cad-muted hover:text-cad-text"
            >
              <RefreshCw className="h-3 w-3" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            className="flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-1 text-xs text-cad-text hover:bg-cad-elevated"
          >
            <Settings className="h-3.5 w-3.5 text-cad-muted" />
            <span className="hidden sm:inline">Settings</span>
          </button>
        </div>
      </header>

      <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} />
    </>
  );
}
