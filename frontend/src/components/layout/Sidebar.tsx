import {
  Box,
  Cpu,
  Download,
  FileCode2,
  FolderKanban,
  Image,
  Layers,
  Shapes,
  Upload,
  Video,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import { useWorkbench } from "../../context/WorkbenchContext";

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: number;
}

export function Sidebar() {
  const { selectedProject, reconstructions, pointCloudJobs, meshJobs, featureJobs } =
    useWorkbench();

  const items: NavItem[] = [
    { to: "/projects", label: "Projects", icon: FolderKanban },
    { to: "/", label: "Upload Workspace", icon: Upload, badge: selectedProject?.total_files },
    { to: "/images", label: "Input Images", icon: Image, badge: selectedProject?.image_count },
    { to: "/videos", label: "Input Videos", icon: Video, badge: selectedProject?.video_count },
    {
      to: "/reconstruction",
      label: "Reconstruction",
      icon: Cpu,
      badge: reconstructions.length || undefined,
    },
    {
      to: "/point-clouds",
      label: "Point Clouds",
      icon: Layers,
      badge: pointCloudJobs.length || undefined,
    },
    { to: "/meshes", label: "Meshes", icon: Box, badge: meshJobs.length || undefined },
    {
      to: "/features",
      label: "Geometric Features",
      icon: Shapes,
      badge: featureJobs.length || undefined,
    },
    { to: "/cad-models", label: "CAD Models", icon: FileCode2 },
    { to: "/exports", label: "Exports", icon: Download },
  ];

  return (
    <aside className="flex w-52 shrink-0 flex-col border-r border-cad-border bg-cad-panel">
      <div className="border-b border-cad-border px-3 py-2 text-[11px] font-semibold tracking-wider text-cad-muted uppercase">
        Pipeline Navigator
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto p-1.5">
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                `flex items-center justify-between px-2.5 py-2 text-xs transition-colors ${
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
      <div className="border-t border-cad-border px-3 py-2 font-mono text-[10px] text-cad-muted">
        Hybrid SfM + Open3D
      </div>
    </aside>
  );
}
