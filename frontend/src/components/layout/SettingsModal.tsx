import { Sliders, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { API_BASE_URL } from "../../api/client";
import { useWorkbench } from "../../context/WorkbenchContext";

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
}

export function SettingsModal({ open, onClose }: SettingsModalProps) {
  const {
    backendConnected,
    backendChecking,
    health,
    systemInfo,
    colmapStatus,
    hybridEngines,
    denseEngines,
    refreshSystemStatus,
  } = useWorkbench();
  const navigate = useNavigate();

  if (!open) return null;

  const colmapDisplay =
    backendChecking && !colmapStatus
      ? "Checking..."
      : colmapStatus
        ? `${colmapStatus.available ? "Available" : "Unavailable"}${colmapStatus.version ? ` (v${colmapStatus.version})` : ""}`
        : "Unavailable";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <div className="w-full max-w-xl border border-cad-border bg-cad-panel text-cad-text shadow-xl">
        <div className="flex items-center justify-between border-b border-cad-border px-4 py-3">
          <h2 className="text-sm font-semibold tracking-wide uppercase">Application Settings</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-cad-muted hover:bg-cad-elevated hover:text-cad-text"
            aria-label="Close settings"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 p-4 text-xs">
          <section className="space-y-2 border border-cad-border bg-cad-surface p-3">
            <div className="font-semibold text-cad-muted uppercase">Backend Connection</div>
            <div className="grid grid-cols-2 gap-2 font-mono">
              <span className="text-cad-muted">API Base URL</span>
              <span>{API_BASE_URL}</span>
              <span className="text-cad-muted">Status</span>
              <span className={backendConnected ? "text-emerald-400" : "text-red-400"}>
                {backendConnected ? "Connected" : "Disconnected"}
              </span>
              <span className="text-cad-muted">API Version</span>
              <span>{health?.version ?? "—"}</span>
              <span className="text-cad-muted">Python Runtime</span>
              <span>{systemInfo ? `${systemInfo.python_version} (${systemInfo.platform})` : "—"}</span>
            </div>
          </section>

          <section className="space-y-2 border border-cad-border bg-cad-surface p-3">
            <div className="font-semibold text-cad-muted uppercase">Upload Constraints</div>
            <div className="grid grid-cols-2 gap-2 font-mono">
              <span className="text-cad-muted">Supported Images</span>
              <span>JPG, JPEG, PNG, WEBP</span>
              <span className="text-cad-muted">Supported Videos</span>
              <span>MP4, MOV, AVI</span>
              <span className="text-cad-muted">Max File Size</span>
              <span>100 MB per file</span>
              <span className="text-cad-muted">Max Batch Count</span>
              <span>50 files per request</span>
              <span className="text-cad-muted">Image Preservation</span>
              <span>Original quality (no compression)</span>
            </div>
          </section>

          <section className="space-y-2 border border-cad-border bg-cad-surface p-3">
            <div className="font-semibold text-cad-muted uppercase">
              Reconstruction &amp; Hybrid Engine Policy
            </div>
            <div className="grid grid-cols-2 gap-2 font-mono">
              <span className="text-cad-muted">COLMAP Engine</span>
              <span
                className={
                  colmapStatus?.available
                    ? "text-emerald-400"
                    : backendChecking && !colmapStatus
                      ? "text-blue-400"
                      : "text-amber-400"
                }
              >
                {colmapDisplay}
              </span>
              <span className="text-cad-muted">Default Engine</span>
              <span>{hybridEngines?.default_engine ?? "colmap"}</span>
              <span className="text-cad-muted">Dense MVS</span>
              <span>
                {denseEngines
                  ? denseEngines.recommended_engine
                    ? `${denseEngines.recommended_engine} ready`
                    : "Requires CUDA COLMAP or OpenMVS"
                  : "—"}
              </span>
              <span className="text-cad-muted">GPU Acceleration</span>
              <span>{colmapStatus?.gpu_enabled ? "Enabled" : "Disabled (CPU-only)"}</span>
              <span className="text-cad-muted">VRAM Budget</span>
              <span>{hybridEngines ? `${hybridEngines.gpu_vram_budget_gb} GB` : "6.0 GB"}</span>
              <span className="text-cad-muted">Concurrent GPU Models</span>
              <span>{hybridEngines?.allow_concurrent_gpu_models ? "Allowed" : "Sequential only"}</span>
            </div>
          </section>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-cad-border px-4 py-3">
          <button
            type="button"
            onClick={() => {
              onClose();
              navigate("/advanced");
            }}
            className="flex items-center gap-1.5 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text hover:bg-cad-elevated"
          >
            <Sliders className="h-3.5 w-3.5 text-cad-muted" />
            <span>Advanced Technical Workspace</span>
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void refreshSystemStatus()}
              className="border border-cad-border bg-cad-surface px-3 py-1.5 text-xs font-medium hover:bg-cad-elevated"
            >
              Re-check Connection
            </button>
            <button
              type="button"
              onClick={onClose}
              className="bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover"
            >
              Close
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
