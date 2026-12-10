import {
  Box,
  Cpu,
  Download,
  FileCode2,
  FolderKanban,
  Image,
  Layers,
  Move3d,
  Shapes,
  Upload,
  Video,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import type { PipelineStageStatus } from "../../api/types";
import { useWorkbench } from "../../context/WorkbenchContext";
import { usePipelineStages } from "../workspace/PipelineStepper";

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: number;
}

const DOT_COLOR: Record<PipelineStageStatus, string> = {
  completed: "bg-emerald-500",
  processing: "bg-blue-400",
  failed: "bg-red-500",
  artifact_unavailable: "bg-amber-500",
  not_started: "bg-cad-border",
};

export function Sidebar() {
  const { selectedProject, setSelectedArtifactId } = useWorkbench();
  const stages = usePipelineStages();

  const workspaceItems: NavItem[] = [
    { to: "/advanced", label: "3D Workbench", icon: Move3d },
    { to: "/advanced/projects", label: "Projects", icon: FolderKanban },
    { to: "/advanced/upload", label: "Upload Media", icon: Upload, badge: selectedProject?.total_files },
    { to: "/advanced/images", label: "Input Images", icon: Image, badge: selectedProject?.image_count },
    { to: "/advanced/videos", label: "Input Videos", icon: Video, badge: selectedProject?.video_count },
  ];

  const stageIcons: Record<number, React.ComponentType<{ className?: string }>> = {
    1: Image,
    2: Cpu,
    3: Layers,
    4: Box,
    5: Box,
    6: Shapes,
    7: FileCode2,
    8: Download,
  };

  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-cad-border bg-cad-panel">
      <div className="border-b border-cad-border px-3 py-2 text-[11px] font-semibold tracking-wider text-cad-muted uppercase">
        Workspace
      </div>
      <nav className="space-y-0.5 p-1.5">
        {workspaceItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/advanced"}
              className={({ isActive }) =>
                `flex items-center justify-between px-2.5 py-1.5 text-xs transition-colors ${
                  isActive
                    ? "border-l-2 border-cad-accent bg-cad-surface font-medium text-cad-text"
                    : "border-l-2 border-transparent text-cad-muted hover:bg-cad-surface/60 hover:text-cad-text"
                }`
              }
            >
              <span className="flex items-center gap-2">
                <Icon className="h-3.5 w-3.5 shrink-0" />
                <span>{item.label}</span>
              </span>
              {typeof item.badge === "number" && (
                <span className="bg-cad-elevated px-1.5 py-0.5 font-mono text-[10px] text-cad-muted">
                  {item.badge}
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="border-y border-cad-border px-3 py-2 text-[11px] font-semibold tracking-wider text-cad-muted uppercase">
        Pipeline Stages (1–8)
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto p-1.5">
        {stages.map((st) => {
          const Icon = stageIcons[st.stageNumber] ?? Box;
          return (
            <NavLink
              key={`${st.stageNumber}-${st.label}`}
              to={`/advanced${st.route}`}
              onClick={() => {
                if (st.artifactId) {
                  setSelectedArtifactId(st.artifactId);
                }
              }}
              className={({ isActive }) =>
                `flex items-center justify-between gap-2 px-2 py-1.5 text-xs transition-colors ${
                  isActive
                    ? "border-l-2 border-cad-accent bg-cad-surface font-medium text-cad-text"
                    : "border-l-2 border-transparent text-cad-muted hover:bg-cad-surface/60 hover:text-cad-text"
                }`
              }
            >
              <span className="flex min-w-0 items-center gap-2">
                <Icon className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{st.label}</span>
              </span>
              <span
                className={`h-2 w-2 shrink-0 rounded-full ${DOT_COLOR[st.status]}`}
                title={`${st.status}: ${st.detail}`}
              />
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-cad-border px-3 py-2 font-mono text-[10px] text-cad-muted">
        Hybrid SfM + Open3D + Three.js
      </div>
    </aside>
  );
}
