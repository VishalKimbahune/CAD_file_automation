import { useNavigate } from "react-router-dom";
import type { PipelineStageStatus } from "../../api/types";
import { useWorkbench } from "../../context/WorkbenchContext";

export interface PipelineStageInfo {
  stageNumber: number;
  label: string;
  status: PipelineStageStatus;
  detail: string;
  artifactId?: string;
  route: string;
}

const STATUS_BADGE_MAP: Record<
  PipelineStageStatus,
  { text: string; classes: string }
> = {
  completed: {
    text: "Completed",
    classes: "border-emerald-800/80 bg-emerald-950/50 text-emerald-300",
  },
  processing: {
    text: "Processing",
    classes: "border-blue-800/80 bg-blue-950/50 text-blue-300",
  },
  failed: {
    text: "Failed",
    classes: "border-red-800/80 bg-red-950/50 text-red-300",
  },
  artifact_unavailable: {
    text: "Artifact unavailable",
    classes: "border-amber-800/80 bg-amber-950/40 text-amber-300",
  },
  not_started: {
    text: "Not started",
    classes: "border-cad-border bg-cad-surface text-cad-muted",
  },
};

export function usePipelineStages(): PipelineStageInfo[] {
  const {
    selectedProject,
    uploads,
    reconstructions,
    latestReconstructionResult,
    denseReconstructions,
    pointCloudJobs,
    meshJobs,
    featureJobs,
    availableArtifacts,
  } = useWorkbench();

  if (!selectedProject) {
    return [
      { stageNumber: 1, label: "Original Photographs", status: "not_started", detail: "No project", route: "/images" },
      { stageNumber: 2, label: "Camera / Sparse Cloud", status: "not_started", detail: "No project", route: "/reconstruction" },
      { stageNumber: 3, label: "Dense Point Cloud", status: "not_started", detail: "No project", route: "/point-clouds" },
      { stageNumber: 4, label: "Reconstructed Mesh", status: "not_started", detail: "No project", route: "/meshes" },
      { stageNumber: 5, label: "Optimized Mesh", status: "not_started", detail: "No project", route: "/meshes" },
      { stageNumber: 6, label: "Geometric Features", status: "not_started", detail: "No project", route: "/features" },
      { stageNumber: 7, label: "Parametric CAD Model", status: "not_started", detail: "Step 11+", route: "/cad-models" },
      { stageNumber: 8, label: "STEP Export", status: "not_started", detail: "Step 11+", route: "/exports" },
    ];
  }

  const imageCount = uploads.filter((u) => u.media_type === "image").length;
  const videoCount = uploads.filter((u) => u.media_type === "video").length;

  // Stage 1: Original photographs / media
  const stage1: PipelineStageInfo = {
    stageNumber: 1,
    label: "Original Photographs",
    status: imageCount > 0 || videoCount > 0 ? "completed" : "not_started",
    detail:
      imageCount > 0 || videoCount > 0
        ? `${imageCount} img${imageCount === 1 ? "" : "s"}, ${videoCount} vid`
        : "No uploads",
    route: "/images",
  };

  // Stage 2: Camera reconstruction / sparse point cloud
  const latestRecon = reconstructions[0] ?? null;
  const sparseArtifact = availableArtifacts.find((a) => a.kind === "sparse_point_cloud");
  let stage2Status: PipelineStageStatus = "not_started";
  let stage2Detail = "Not run";
  if (latestRecon) {
    if (latestRecon.status === "failed") {
      stage2Status = "failed";
      stage2Detail = "SfM failed";
    } else if (latestRecon.status === "completed") {
      if (sparseArtifact) {
        stage2Status = "completed";
        stage2Detail = latestReconstructionResult
          ? `${latestReconstructionResult.num_sparse_points} pts (${latestReconstructionResult.num_registered_images} cams)`
          : "Sparse PLY ready";
      } else {
        stage2Status = "artifact_unavailable";
        stage2Detail = "No sparse file";
      }
    } else {
      stage2Status = "processing";
      stage2Detail = latestRecon.stage;
    }
  }

  // Stage 3: Dense MVS Reconstruction (or fallback to Open3D filtered cloud if run separately)
  const latestDense = denseReconstructions[0] ?? null;
  const latestPcd = pointCloudJobs[0] ?? null;
  const denseArtifact = availableArtifacts.find((a) => a.kind === "dense_point_cloud");
  const pcdArtifact = availableArtifacts.find((a) => a.kind === "processed_point_cloud");
  let stage3Status: PipelineStageStatus = "not_started";
  let stage3Detail = "Dense MVS not run";
  let stage3ArtifactId: string | undefined;
  if (latestDense) {
    if (latestDense.status === "failed") {
      stage3Status = "failed";
      stage3Detail = "MVS failed";
    } else if (latestDense.status === "completed") {
      if (denseArtifact) {
        stage3Status = "completed";
        stage3Detail = `${latestDense.quality_report?.dense_point_count?.toLocaleString() ?? "?"} dense pts`;
        stage3ArtifactId = denseArtifact.id;
      } else {
        stage3Status = "artifact_unavailable";
        stage3Detail = "Dense PLY missing";
      }
    } else {
      stage3Status = "processing";
      stage3Detail = latestDense.stage;
    }
  } else if (latestPcd) {
    if (latestPcd.status === "failed") {
      stage3Status = "failed";
      stage3Detail = "Open3D failed";
    } else if (latestPcd.status === "completed") {
      if (pcdArtifact) {
        stage3Status = "completed";
        stage3Detail = `${latestPcd.output_stats?.point_count ?? "?"} pts (Open3D)`;
        stage3ArtifactId = pcdArtifact.id;
      } else {
        stage3Status = "artifact_unavailable";
        stage3Detail = "PLY missing";
      }
    } else {
      stage3Status = "processing";
      stage3Detail = latestPcd.stage;
    }
  }

  // Stage 4 & 5: Reconstructed Mesh (raw) & Optimized Mesh
  const latestMesh = meshJobs[0] ?? null;
  const rawMeshArtifact = availableArtifacts.find((a) => a.kind === "raw_mesh");
  const optMeshArtifact =
    availableArtifacts.find((a) => a.kind === "optimized_mesh") ??
    availableArtifacts.find((a) => a.kind === "glb_preview");

  const deriveMeshStage = (
    num: number,
    label: string,
    artifactId: string | undefined,
    detailReady: string
  ): PipelineStageInfo => {
    if (!latestMesh) {
      return { stageNumber: num, label, status: "not_started", detail: "Not run", route: "/meshes" };
    }
    if (latestMesh.status === "failed") {
      return { stageNumber: num, label, status: "failed", detail: "Failed", route: "/meshes" };
    }
    if (latestMesh.status === "completed") {
      if (artifactId) {
        return {
          stageNumber: num,
          label,
          status: "completed",
          detail: detailReady,
          artifactId,
          route: "/meshes",
        };
      }
      return {
        stageNumber: num,
        label,
        status: "artifact_unavailable",
        detail: "File missing",
        route: "/meshes",
      };
    }
    return {
      stageNumber: num,
      label,
      status: "processing",
      detail: latestMesh.stage,
      route: "/meshes",
    };
  };

  const stage4 = deriveMeshStage(
    4,
    "Reconstructed Mesh",
    rawMeshArtifact?.id,
    `${latestMesh?.raw_mesh_triangle_count ?? "?"} tris`
  );
  const stage5 = deriveMeshStage(
    5,
    "Optimized Mesh",
    optMeshArtifact?.id,
    `${latestMesh?.quality_report?.triangle_count ?? "?"} tris`
  );

  // Stage 6: Recognized geometric features
  const latestFeat = featureJobs[0] ?? null;
  let stage6Status: PipelineStageStatus = "not_started";
  let stage6Detail = "Not run";
  if (latestFeat) {
    if (latestFeat.status === "failed") {
      stage6Status = "failed";
      stage6Detail = "Failed";
    } else if (latestFeat.status === "completed") {
      if (latestFeat.report_relative_path) {
        stage6Status = "completed";
        stage6Detail = `${latestFeat.feature_count} feature(s)`;
      } else {
        stage6Status = "artifact_unavailable";
        stage6Detail = "Report missing";
      }
    } else {
      stage6Status = "processing";
      stage6Detail = latestFeat.stage;
    }
  }

  return [
    stage1,
    {
      stageNumber: 2,
      label: "Camera / Sparse Cloud",
      status: stage2Status,
      detail: stage2Detail,
      artifactId: sparseArtifact?.id,
      route: "/reconstruction",
    },
    {
      stageNumber: 3,
      label: "Dense Point Cloud",
      status: stage3Status,
      detail: stage3Detail,
      artifactId: stage3ArtifactId,
      route: "/dense",
    },
    stage4,
    stage5,
    {
      stageNumber: 6,
      label: "Geometric Features",
      status: stage6Status,
      detail: stage6Detail,
      route: "/features",
    },
    {
      stageNumber: 7,
      label: "Parametric CAD Model",
      status: "not_started",
      detail: "Step 11+",
      route: "/cad-models",
    },
    {
      stageNumber: 8,
      label: "STEP Export",
      status: "not_started",
      detail: "Step 11+",
      route: "/exports",
    },
  ];
}

export function PipelineStepper({
  onSelectStageView,
}: {
  onSelectStageView?: (stageNumber: number) => void;
}) {
  const stages = usePipelineStages();
  const { selectedArtifactId, setSelectedArtifactId } = useWorkbench();
  const navigate = useNavigate();

  return (
    <div className="border border-cad-border bg-cad-panel">
      <div className="flex items-center justify-between border-b border-cad-border px-3 py-1.5 text-[11px]">
        <span className="font-semibold text-cad-muted uppercase">
          Reconstruction Pipeline Stages
        </span>
        <span className="font-mono text-cad-muted">
          Click a stage to inspect its artifact or open its workspace
        </span>
      </div>
      <div className="grid grid-cols-2 gap-1.5 p-2 sm:grid-cols-4 xl:grid-cols-8">
        {stages.map((st) => {
          const badge = STATUS_BADGE_MAP[st.status];
          const isViewing = Boolean(st.artifactId && st.artifactId === selectedArtifactId);
          return (
            <button
              key={st.stageNumber}
              type="button"
              onClick={() => {
                if (st.artifactId) {
                  setSelectedArtifactId(st.artifactId);
                }
                if (onSelectStageView) {
                  onSelectStageView(st.stageNumber);
                } else {
                  navigate(`/advanced${st.route}`);
                }
              }}
              className={`flex flex-col items-start justify-between border p-2 text-left transition-colors ${
                isViewing
                  ? "border-cad-accent bg-cad-elevated"
                  : "border-cad-border bg-cad-surface hover:bg-cad-elevated/60"
              }`}
            >
              <div className="flex w-full items-center justify-between gap-1">
                <span className="font-mono text-[10px] text-cad-muted">
                  0{st.stageNumber}
                </span>
                <span className={`border px-1 py-0.5 font-mono text-[9px] ${badge.classes}`}>
                  {badge.text}
                </span>
              </div>
              <div className="mt-1.5 text-[11px] font-medium leading-tight text-cad-text">
                {st.label}
              </div>
              <div className="mt-1 truncate font-mono text-[10px] text-cad-muted">
                {st.detail}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
