import { Box, RefreshCw, Settings } from "lucide-react";
import { useState } from "react";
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
  } = useWorkbench();
  const [settingsOpen, setSettingsOpen] = useState(false);

  return (
    <>
      <header className="flex h-11 shrink-0 items-center justify-between border-b border-cad-border bg-cad-panel px-3">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <Box className="h-4 w-4 text-cad-accent" />
            <span className="text-xs font-semibold tracking-wider text-cad-text uppercase">
              CAD File Automation
            </span>
          </div>

          <span className="h-4 w-px bg-cad-border" />

          <div className="flex items-center gap-2 text-xs">
            <span className="text-cad-muted">Project:</span>
            {projects.length > 0 ? (
              <select
                value={selectedProject?.project_id ?? ""}
                onChange={(e) => {
                  if (e.target.value) void selectProject(e.target.value);
                }}
                aria-label="Active Project"
                className="border border-cad-border bg-cad-surface px-2 py-1 text-xs text-cad-text focus:border-cad-accent focus:outline-none"
              >
                {projects.map((p) => (
                  <option key={p.project_id} value={p.project_id}>
                    {p.name} ({shortUuid(p.project_id)})
                  </option>
                ))}
              </select>
            ) : (
              <span className="border border-cad-border bg-cad-surface px-2 py-0.5 font-mono text-xs text-cad-muted">
                No active project
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div
            className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-2 py-1 text-xs"
            title={colmapStatus?.detail ?? "COLMAP status"}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                colmapStatus?.available ? "bg-emerald-500" : "bg-amber-500"
              }`}
            />
            <span className="font-mono text-cad-muted">
              COLMAP {colmapStatus?.available ? colmapStatus.version ?? "Ready" : "Unavailable"}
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
              className="ml-1 text-cad-muted hover:text-cad-text"
            >
              <RefreshCw className="h-3 w-3" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            className="flex items-center gap-1 border border-cad-border bg-cad-surface px-2.5 py-1 text-xs text-cad-text hover:bg-cad-elevated"
          >
            <Settings className="h-3.5 w-3.5 text-cad-muted" />
            <span>Settings</span>
          </button>
        </div>
      </header>

      <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} />
    </>
  );
}
