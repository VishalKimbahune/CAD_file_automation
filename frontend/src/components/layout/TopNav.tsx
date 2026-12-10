import { Box, FolderOpen, Home, Plus, Settings } from "lucide-react";
import { useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { useWorkbench } from "../../context/WorkbenchContext";
import { SettingsModal } from "./SettingsModal";

export function TopNav() {
  const { backendConnected, backendChecking, colmapStatus } = useWorkbench();
  const [settingsOpen, setSettingsOpen] = useState(false);

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium transition-colors ${
      isActive
        ? "bg-cad-surface text-cad-text border border-cad-border"
        : "text-cad-muted hover:text-cad-text border border-transparent"
    }`;

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-cad-border bg-cad-panel">
        <div className="mx-auto flex h-13 max-w-6xl items-center justify-between gap-4 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-6">
            <Link to="/" className="flex items-center gap-2 text-cad-text">
              <Box className="h-4 w-4 text-cad-accent" />
              <span className="text-sm font-semibold tracking-tight">CAD File Automation</span>
            </Link>

            <nav className="flex items-center gap-1" aria-label="Primary Navigation">
              <NavLink to="/" end className={navLinkClass}>
                <Home className="h-3.5 w-3.5" />
                <span>Home</span>
              </NavLink>
              <NavLink to="/projects" className={navLinkClass}>
                <FolderOpen className="h-3.5 w-3.5" />
                <span>My Projects</span>
              </NavLink>
              <NavLink to="/create" className={navLinkClass}>
                <Plus className="h-3.5 w-3.5" />
                <span>Create New</span>
              </NavLink>
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <div
              className="hidden items-center gap-2 border border-cad-border bg-cad-surface px-2.5 py-1 text-[11px] text-cad-muted sm:flex"
              title={
                colmapStatus?.detail ??
                (backendConnected ? "System status" : "Connecting to backend API")
              }
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  backendChecking
                    ? "bg-blue-400"
                    : !backendConnected
                      ? "bg-red-500"
                      : colmapStatus?.available
                        ? "bg-emerald-500"
                        : "bg-amber-500"
                }`}
              />
              <span>
                {backendChecking
                  ? "Checking system..."
                  : !backendConnected
                    ? "Offline"
                    : colmapStatus?.available
                      ? `Engine Ready (${colmapStatus.version ?? "COLMAP"})`
                      : "COLMAP Unavailable"}
              </span>
            </div>

            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              aria-label="Open Settings and Diagnostics"
              title="Settings & System Diagnostics"
              className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-2.5 py-1 text-xs text-cad-muted hover:bg-cad-elevated hover:text-cad-text"
            >
              <Settings className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Settings</span>
            </button>
          </div>
        </div>
      </header>

      <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} />
    </>
  );
}
