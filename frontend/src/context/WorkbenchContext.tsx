import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { extractApiError } from "../api/client";
import {
  getDenseFileUrl,
  getDenseReconstructionJob,
  listDenseReconstructions,
  startDenseReconstruction,
} from "../api/dense";
import {
  getFeatureJob,
  getFeatureReport,
  listFeatureJobs,
  startFeatureRecognition,
} from "../api/features";
import { getMeshFileUrl, getMeshJob, listMeshJobs } from "../api/meshes";
import { getPointCloudFileUrl, getPointCloudJob, listPointCloudJobs } from "../api/pointclouds";
import { createProject, getProject, listProjects } from "../api/projects";
import {
  getReconstructionInputs,
  getReconstructionJob,
  getReconstructionResult,
  getReconstructionSparsePlyUrl,
  listReconstructions,
  startReconstruction,
} from "../api/reconstructions";
import {
  getColmapStatus,
  getDenseEngines,
  getHealth,
  getHybridEngines,
  getSystemInfo,
} from "../api/system";
import { deleteProjectUpload, listProjectUploads } from "../api/uploads";
import type {
  ColmapStatusResponse,
  DenseEnginesStatusResponse,
  DenseReconstructionJobResponse,
  DenseReconstructionOptions,
  DisplayMode,
  FeatureRecognitionJobResponse,
  FeatureRecognitionOptions,
  FeatureRecognitionReportResponse,
  HealthResponse,
  HybridEnginesStatusResponse,
  LoadedGeometryStats,
  MeshJobResponse,
  PointCloudJobResponse,
  ProjectCreateRequest,
  ProjectResponse,
  ReconstructionEngineType,
  ReconstructionInputsSummary,
  ReconstructionJobResponse,
  ReconstructionResultResponse,
  SystemInfoResponse,
  UploadMetadataResponse,
  ViewerArtifactDescriptor,
} from "../api/types";
import { shortUuid } from "../utils/format";

const ACTIVE_RECON_STATUSES = new Set([
  "queued",
  "preparing",
  "feature_extraction",
  "feature_matching",
  "sparse_reconstruction",
]);

const ACTIVE_DENSE_STATUSES = new Set([
  "queued",
  "validating",
  "undistorting",
  "depth_estimation",
  "fusion",
  "evaluating",
]);

const ACTIVE_SIMPLE_STATUSES = new Set(["queued", "processing"]);

interface WorkbenchContextValue {
  backendConnected: boolean;
  backendChecking: boolean;
  backendError: string | null;
  health: HealthResponse | null;
  systemInfo: SystemInfoResponse | null;
  colmapStatus: ColmapStatusResponse | null;
  hybridEngines: HybridEnginesStatusResponse | null;
  denseEngines: DenseEnginesStatusResponse | null;
  projects: ProjectResponse[];
  projectsLoading: boolean;
  selectedProject: ProjectResponse | null;
  uploads: UploadMetadataResponse[];
  uploadsLoading: boolean;
  selectedUpload: UploadMetadataResponse | null;
  reconstructions: ReconstructionJobResponse[];
  latestReconstructionResult: ReconstructionResultResponse | null;
  reconstructionInputsMap: Record<string, ReconstructionInputsSummary>;
  denseReconstructions: DenseReconstructionJobResponse[];
  pointCloudJobs: PointCloudJobResponse[];
  meshJobs: MeshJobResponse[];
  featureJobs: FeatureRecognitionJobResponse[];
  latestFeatureReport: FeatureRecognitionReportResponse | null;

  // 3D Viewport & Artifact State
  availableArtifacts: ViewerArtifactDescriptor[];
  selectedArtifactId: string | null;
  selectedArtifact: ViewerArtifactDescriptor | null;
  setSelectedArtifactId: (id: string | null) => void;
  displayMode: DisplayMode;
  setDisplayMode: (mode: DisplayMode) => void;
  showGrid: boolean;
  setShowGrid: (show: boolean) => void;
  showAxes: boolean;
  setShowAxes: (show: boolean) => void;
  showPrimaryLayer: boolean;
  setShowPrimaryLayer: (show: boolean) => void;
  pointSize: number;
  setPointSize: (size: number) => void;
  fitTrigger: number;
  triggerFitToObject: () => void;
  loadedGeometryStats: LoadedGeometryStats | null;
  setLoadedGeometryStats: (stats: LoadedGeometryStats | null) => void;

  // Actions
  refreshSystemStatus: () => Promise<void>;
  refreshProjects: () => Promise<void>;
  selectProject: (projectId: string) => Promise<void>;
  createNewProject: (payload?: ProjectCreateRequest) => Promise<ProjectResponse>;
  refreshProjectData: (projectId?: string) => Promise<void>;
  setSelectedUpload: (file: UploadMetadataResponse | null) => void;
  removeUploadedFile: (fileId: string) => Promise<void>;
  triggerReconstruction: (engine?: ReconstructionEngineType) => Promise<ReconstructionJobResponse>;
  triggerDenseReconstruction: (
    sourceReconstructionJobId: string,
    options?: DenseReconstructionOptions
  ) => Promise<DenseReconstructionJobResponse>;
  triggerFeatureRecognition: (
    meshJobId: string,
    options?: FeatureRecognitionOptions
  ) => Promise<FeatureRecognitionJobResponse>;
}

const WorkbenchContext = createContext<WorkbenchContextValue | null>(null);

export function WorkbenchProvider({ children }: { children: React.ReactNode }) {
  const [backendConnected, setBackendConnected] = useState(false);
  const [backendChecking, setBackendChecking] = useState(true);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [systemInfo, setSystemInfo] = useState<SystemInfoResponse | null>(null);
  const [colmapStatus, setColmapStatus] = useState<ColmapStatusResponse | null>(null);
  const [hybridEngines, setHybridEngines] = useState<HybridEnginesStatusResponse | null>(null);
  const [denseEngines, setDenseEngines] = useState<DenseEnginesStatusResponse | null>(null);

  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [selectedProject, setSelectedProject] = useState<ProjectResponse | null>(null);

  const [uploads, setUploads] = useState<UploadMetadataResponse[]>([]);
  const [uploadsLoading, setUploadsLoading] = useState(false);
  const [selectedUpload, setSelectedUpload] = useState<UploadMetadataResponse | null>(null);

  const [reconstructions, setReconstructions] = useState<ReconstructionJobResponse[]>([]);
  const [latestReconstructionResult, setLatestReconstructionResult] =
    useState<ReconstructionResultResponse | null>(null);
  const [reconstructionInputsMap, setReconstructionInputsMap] = useState<
    Record<string, ReconstructionInputsSummary>
  >({});
  const [denseReconstructions, setDenseReconstructions] = useState<
    DenseReconstructionJobResponse[]
  >([]);
  const [pointCloudJobs, setPointCloudJobs] = useState<PointCloudJobResponse[]>([]);
  const [meshJobs, setMeshJobs] = useState<MeshJobResponse[]>([]);
  const [featureJobs, setFeatureJobs] = useState<FeatureRecognitionJobResponse[]>([]);
  const [latestFeatureReport, setLatestFeatureReport] =
    useState<FeatureRecognitionReportResponse | null>(null);

  // Viewport & display state
  const [selectedArtifactId, setSelectedArtifactId] = useState<string | null>(null);
  const [displayMode, setDisplayMode] = useState<DisplayMode>("shaded");
  const [showGrid, setShowGrid] = useState(true);
  const [showAxes, setShowAxes] = useState(true);
  const [showPrimaryLayer, setShowPrimaryLayer] = useState(true);
  const [pointSize, setPointSize] = useState(4);
  const [fitTrigger, setFitTrigger] = useState(0);
  const [loadedGeometryStats, setLoadedGeometryStats] =
    useState<LoadedGeometryStats | null>(null);

  const triggerFitToObject = useCallback(() => {
    setFitTrigger((n) => n + 1);
  }, []);

  const refreshSystemStatus = useCallback(async () => {
    setBackendChecking(true);
    try {
      const [hRes, infoRes, colmapRes, enginesRes, denseRes] = await Promise.allSettled([
        getHealth(),
        getSystemInfo(),
        getColmapStatus(),
        getHybridEngines(),
        getDenseEngines(),
      ]);

      if (hRes.status === "fulfilled") {
        setHealth(hRes.value);
        setBackendConnected(true);
        setBackendError(null);
      } else {
        const apiErr = extractApiError(hRes.reason);
        setBackendConnected(false);
        setBackendError(apiErr.message);
      }

      if (infoRes.status === "fulfilled") {
        setSystemInfo(infoRes.value);
      }
      if (colmapRes.status === "fulfilled") {
        setColmapStatus(colmapRes.value);
      }
      if (enginesRes.status === "fulfilled") {
        setHybridEngines(enginesRes.value);
      }
      if (denseRes.status === "fulfilled") {
        setDenseEngines(denseRes.value);
      }
    } finally {
      setBackendChecking(false);
    }
  }, []);

  const refreshProjectData = useCallback(
    async (explicitProjectId?: string) => {
      const targetId = explicitProjectId ?? selectedProject?.project_id;
      if (!targetId) return;

      setUploadsLoading(true);
      try {
        const [proj, upList, reconList, denseList, pcdList, meshList, featList] = await Promise.all([
          getProject(targetId),
          listProjectUploads(targetId),
          listReconstructions(targetId),
          listDenseReconstructions(targetId),
          listPointCloudJobs(targetId),
          listMeshJobs(targetId),
          listFeatureJobs(targetId),
        ]);
        setSelectedProject(proj);
        setProjects((prev) =>
          prev.map((p) => (p.project_id === proj.project_id ? proj : p))
        );
        setUploads(upList.files);
        setSelectedUpload((prev) => {
          if (!prev) return upList.files[0] ?? null;
          return upList.files.find((f) => f.file_id === prev.file_id) ?? upList.files[0] ?? null;
        });
        setReconstructions(reconList.jobs);
        setDenseReconstructions(denseList.jobs);
        setPointCloudJobs(pcdList.jobs);
        setMeshJobs(meshList.jobs);
        setFeatureJobs(featList.jobs);

        const latestCompletedRecon = reconList.jobs.find((j) => j.status === "completed");
        if (latestCompletedRecon) {
          try {
            const [res, inputs] = await Promise.all([
              getReconstructionResult(targetId, latestCompletedRecon.job_id),
              getReconstructionInputs(targetId, latestCompletedRecon.job_id),
            ]);
            setLatestReconstructionResult(res);
            setReconstructionInputsMap({ [latestCompletedRecon.job_id]: inputs });
          } catch {
            setLatestReconstructionResult(null);
            setReconstructionInputsMap({});
          }
        } else {
          setLatestReconstructionResult(null);
          setReconstructionInputsMap({});
        }

        const latestCompletedFeat = featList.jobs.find((j) => j.status === "completed");
        if (latestCompletedFeat) {
          try {
            const rep = await getFeatureReport(targetId, latestCompletedFeat.job_id);
            setLatestFeatureReport(rep);
          } catch {
            setLatestFeatureReport(null);
          }
        } else {
          setLatestFeatureReport(null);
        }
      } catch (err) {
        const apiErr = extractApiError(err);
        if (apiErr.isNetworkError) {
          setBackendConnected(false);
          setBackendError(apiErr.message);
        }
      } finally {
        setUploadsLoading(false);
      }
    },
    [selectedProject?.project_id]
  );

  const refreshProjects = useCallback(async () => {
    setProjectsLoading(true);
    try {
      const res = await listProjects();
      setProjects(res.projects);
      if (res.projects.length > 0) {
        const stillExists = selectedProject
          ? res.projects.find((p) => p.project_id === selectedProject.project_id)
          : null;
        const target = stillExists ?? res.projects[0];
        if (!selectedProject || selectedProject.project_id !== target.project_id) {
          await refreshProjectData(target.project_id);
        }
      } else {
        setSelectedProject(null);
        setUploads([]);
        setSelectedUpload(null);
        setReconstructions([]);
        setLatestReconstructionResult(null);
        setReconstructionInputsMap({});
        setDenseReconstructions([]);
        setPointCloudJobs([]);
        setMeshJobs([]);
        setFeatureJobs([]);
        setLatestFeatureReport(null);
      }
    } catch (err) {
      const apiErr = extractApiError(err);
      if (apiErr.isNetworkError) {
        setBackendConnected(false);
        setBackendError(apiErr.message);
      }
    } finally {
      setProjectsLoading(false);
    }
  }, [refreshProjectData, selectedProject]);

  const selectProject = useCallback(
    async (projectId: string) => {
      setLoadedGeometryStats(null);
      setSelectedArtifactId(null);
      await refreshProjectData(projectId);
    },
    [refreshProjectData]
  );

  const createNewProject = useCallback(async (payload?: ProjectCreateRequest) => {
    const created = await createProject(payload);
    setProjects((prev) => [created, ...prev]);
    setSelectedProject(created);
    setUploads([]);
    setSelectedUpload(null);
    setReconstructions([]);
    setLatestReconstructionResult(null);
    setReconstructionInputsMap({});
    setDenseReconstructions([]);
    setPointCloudJobs([]);
    setMeshJobs([]);
    setFeatureJobs([]);
    setLatestFeatureReport(null);
    setSelectedArtifactId(null);
    setLoadedGeometryStats(null);
    return created;
  }, []);

  const removeUploadedFile = useCallback(
    async (fileId: string) => {
      if (!selectedProject) return;
      await deleteProjectUpload(selectedProject.project_id, fileId);
      await refreshProjectData(selectedProject.project_id);
    },
    [refreshProjectData, selectedProject]
  );

  const triggerReconstruction = useCallback(
    async (engine?: ReconstructionEngineType) => {
      if (!selectedProject) {
        throw new Error("Select or create a project before starting reconstruction.");
      }
      const job = await startReconstruction(selectedProject.project_id, engine);
      await refreshProjectData(selectedProject.project_id);
      return job;
    },
    [refreshProjectData, selectedProject]
  );

  const triggerDenseReconstruction = useCallback(
    async (sourceReconstructionJobId: string, options?: DenseReconstructionOptions) => {
      if (!selectedProject) {
        throw new Error("Select or create a project before starting dense reconstruction.");
      }
      const job = await startDenseReconstruction(selectedProject.project_id, {
        source_reconstruction_job_id: sourceReconstructionJobId,
        options,
      });
      await refreshProjectData(selectedProject.project_id);
      return job;
    },
    [refreshProjectData, selectedProject]
  );

  const triggerFeatureRecognition = useCallback(
    async (meshJobId: string, options?: FeatureRecognitionOptions) => {
      if (!selectedProject) {
        throw new Error("Select or create a project before starting feature recognition.");
      }
      const job = await startFeatureRecognition(selectedProject.project_id, {
        mesh_job_id: meshJobId,
        options,
      });
      await refreshProjectData(selectedProject.project_id);
      return job;
    },
    [refreshProjectData, selectedProject]
  );

  // Build ordered list of real 3D artifacts generated in the active project
  const availableArtifacts = useMemo<ViewerArtifactDescriptor[]>(() => {
    if (!selectedProject) return [];
    const pid = selectedProject.project_id;
    const list: ViewerArtifactDescriptor[] = [];

    for (const mesh of meshJobs) {
      if (mesh.status !== "completed") continue;
      if (mesh.optimized_mesh_relative_path) {
        list.push({
          id: `mesh-opt-${mesh.job_id}`,
          stageNumber: 5,
          stageLabel: "Optimized Mesh",
          kind: "optimized_mesh",
          format: "ply",
          label: `Optimized Mesh (${mesh.algorithm}, ${shortUuid(mesh.job_id)})`,
          jobId: mesh.job_id,
          downloadUrl: getMeshFileUrl(pid, mesh.job_id, "optimized"),
          pointCount: mesh.quality_report?.vertex_count ?? null,
          triangleCount: mesh.quality_report?.triangle_count ?? null,
          boundingBox: mesh.quality_report?.bounding_box ?? null,
          coordinateFrame: "source_mesh_coordinate_system",
          scaleCalibrated: false,
          metadataSummary: {
            algorithm: mesh.algorithm,
            watertight: mesh.quality_report?.is_watertight ?? null,
            rms_deviation: mesh.quality_report?.deviation_from_input?.rms_distance ?? null,
            cad_strategy: mesh.geometry_profile?.recommended_cad_strategy ?? null,
          },
        });
      }
      if (mesh.preview_glb_relative_path) {
        list.push({
          id: `mesh-glb-${mesh.job_id}`,
          stageNumber: 5,
          stageLabel: "Optimized Mesh (GLB)",
          kind: "glb_preview",
          format: "glb",
          label: `Mesh Preview GLB (${mesh.algorithm}, ${shortUuid(mesh.job_id)})`,
          jobId: mesh.job_id,
          downloadUrl: getMeshFileUrl(pid, mesh.job_id, "glb"),
          pointCount: mesh.quality_report?.vertex_count ?? null,
          triangleCount: mesh.quality_report?.triangle_count ?? null,
          boundingBox: mesh.quality_report?.bounding_box ?? null,
          coordinateFrame: "source_mesh_coordinate_system",
          scaleCalibrated: false,
          metadataSummary: {
            algorithm: mesh.algorithm,
            watertight: mesh.quality_report?.is_watertight ?? null,
          },
        });
      }
      if (mesh.raw_mesh_relative_path) {
        list.push({
          id: `mesh-raw-${mesh.job_id}`,
          stageNumber: 4,
          stageLabel: "Reconstructed Mesh (Raw)",
          kind: "raw_mesh",
          format: "ply",
          label: `Reconstructed Mesh Raw (${mesh.algorithm}, ${shortUuid(mesh.job_id)})`,
          jobId: mesh.job_id,
          downloadUrl: getMeshFileUrl(pid, mesh.job_id, "raw"),
          pointCount: mesh.raw_mesh_vertex_count ?? null,
          triangleCount: mesh.raw_mesh_triangle_count ?? null,
          boundingBox: mesh.quality_report?.bounding_box ?? null,
          coordinateFrame: "source_mesh_coordinate_system",
          scaleCalibrated: false,
          metadataSummary: {
            algorithm: mesh.algorithm,
            raw_vertices: mesh.raw_mesh_vertex_count,
            raw_triangles: mesh.raw_mesh_triangle_count,
          },
        });
      }
    }

    for (const dense of denseReconstructions) {
      if (dense.status !== "completed" || !dense.output_ply_relative_path) continue;
      const qr = dense.quality_report;
      list.push({
        id: `dense-${dense.job_id}`,
        stageNumber: 3,
        stageLabel: "Dense Point Cloud (MVS)",
        kind: "dense_point_cloud",
        format: "ply",
        label: `Dense MVS Cloud (${dense.engine}, ${qr?.dense_point_count?.toLocaleString() ?? "?"} pts, ${shortUuid(dense.job_id)})`,
        jobId: dense.job_id,
        downloadUrl: getDenseFileUrl(pid, dense.job_id),
        pointCount: qr?.dense_point_count ?? null,
        triangleCount: 0,
        boundingBox: qr?.bounding_box ?? null,
        coordinateFrame: qr?.coordinate_frame ?? "sfm_arbitrary_scale",
        scaleCalibrated: qr?.scale_calibrated ?? false,
        metadataSummary: {
          engine: dense.engine,
          engine_version: qr?.engine_version ?? null,
          registered_cameras: qr?.registered_cameras ?? null,
          unregistered_photographs: qr?.rejected_or_unregistered_photographs ?? null,
          duration_s: qr?.processing_duration_seconds ?? null,
        },
      });
    }

    for (const pcd of pointCloudJobs) {
      if (pcd.status !== "completed" || !pcd.output_relative_path) continue;
      list.push({
        id: `pcd-${pcd.job_id}`,
        stageNumber: 3,
        stageLabel: "Filtered Point Cloud (Open3D)",
        kind: "processed_point_cloud",
        format: "ply",
        label: `Processed Point Cloud (${pcd.output_stats?.point_count ?? "?"} pts, ${shortUuid(pcd.job_id)})`,
        jobId: pcd.job_id,
        downloadUrl: getPointCloudFileUrl(pid, pcd.job_id),
        pointCount: pcd.output_stats?.point_count ?? null,
        triangleCount: 0,
        boundingBox: pcd.output_stats?.bounding_box ?? null,
        coordinateFrame: "source_point_cloud_frame",
        scaleCalibrated: false,
        metadataSummary: {
          source_file: pcd.original_filename,
          normals_estimated: pcd.normals_estimated,
          outliers_removed: pcd.removed_outliers_count,
        },
      });
    }

    for (const recon of reconstructions) {
      if (recon.status !== "completed") continue;
      const isLatest = latestReconstructionResult?.job_id === recon.job_id;
      const sparsePts = isLatest ? latestReconstructionResult.num_sparse_points : null;
      list.push({
        id: `sparse-${recon.job_id}`,
        stageNumber: 2,
        stageLabel: "Sparse Point Cloud (COLMAP)",
        kind: "sparse_point_cloud",
        format: "ply",
        label: `Sparse SfM Cloud (${recon.engine.toUpperCase()}${sparsePts ? `, ${sparsePts} pts` : ""}, ${shortUuid(recon.job_id)})`,
        jobId: recon.job_id,
        downloadUrl: getReconstructionSparsePlyUrl(pid, recon.job_id),
        pointCount: sparsePts,
        triangleCount: 0,
        boundingBox: null,
        coordinateFrame: "sfm_arbitrary_scale",
        scaleCalibrated: false,
        metadataSummary: {
          engine: recon.engine,
          prepared_images: recon.prepared_image_count,
          registered_images: isLatest ? latestReconstructionResult.num_registered_images : null,
          num_cameras: isLatest ? latestReconstructionResult.num_cameras : null,
        },
      });
    }

    return list;
  }, [
    denseReconstructions,
    latestReconstructionResult,
    meshJobs,
    pointCloudJobs,
    reconstructions,
    selectedProject,
  ]);

  // Keep selectedArtifactId synced with newest available artifact
  useEffect(() => {
    if (availableArtifacts.length === 0) {
      setSelectedArtifactId(null);
      setLoadedGeometryStats(null);
      return;
    }
    const stillExists = availableArtifacts.some((a) => a.id === selectedArtifactId);
    if (!stillExists) {
      setSelectedArtifactId(availableArtifacts[0].id);
    }
  }, [availableArtifacts, selectedArtifactId]);

  const selectedArtifact = useMemo(
    () => availableArtifacts.find((a) => a.id === selectedArtifactId) ?? null,
    [availableArtifacts, selectedArtifactId]
  );

  useEffect(() => {
    void (async () => {
      await refreshSystemStatus();
      await refreshProjects();
    })();
    // Initial load only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Poll active jobs across stages
  useEffect(() => {
    if (!selectedProject) return;
    const activeRecon = reconstructions.find((j) => ACTIVE_RECON_STATUSES.has(j.status));
    const activeDense = denseReconstructions.find((j) => ACTIVE_DENSE_STATUSES.has(j.status));
    const activePcd = pointCloudJobs.find((j) => ACTIVE_SIMPLE_STATUSES.has(j.status));
    const activeMesh = meshJobs.find((j) => ACTIVE_SIMPLE_STATUSES.has(j.status));
    const activeFeat = featureJobs.find((j) => ACTIVE_SIMPLE_STATUSES.has(j.status));

    if (!activeRecon && !activeDense && !activePcd && !activeMesh && !activeFeat) return;

    const timer = window.setInterval(async () => {
      try {
        let finished = false;
        if (activeRecon) {
          const u = await getReconstructionJob(selectedProject.project_id, activeRecon.job_id);
          setReconstructions((prev) => prev.map((j) => (j.job_id === u.job_id ? u : j)));
          if (!ACTIVE_RECON_STATUSES.has(u.status)) finished = true;
        }
        if (activeDense) {
          const u = await getDenseReconstructionJob(selectedProject.project_id, activeDense.job_id);
          setDenseReconstructions((prev) => prev.map((j) => (j.job_id === u.job_id ? u : j)));
          if (!ACTIVE_DENSE_STATUSES.has(u.status)) finished = true;
        }
        if (activePcd) {
          const u = await getPointCloudJob(selectedProject.project_id, activePcd.job_id);
          setPointCloudJobs((prev) => prev.map((j) => (j.job_id === u.job_id ? u : j)));
          if (!ACTIVE_SIMPLE_STATUSES.has(u.status)) finished = true;
        }
        if (activeMesh) {
          const u = await getMeshJob(selectedProject.project_id, activeMesh.job_id);
          setMeshJobs((prev) => prev.map((j) => (j.job_id === u.job_id ? u : j)));
          if (!ACTIVE_SIMPLE_STATUSES.has(u.status)) finished = true;
        }
        if (activeFeat) {
          const u = await getFeatureJob(selectedProject.project_id, activeFeat.job_id);
          setFeatureJobs((prev) => prev.map((j) => (j.job_id === u.job_id ? u : j)));
          if (!ACTIVE_SIMPLE_STATUSES.has(u.status)) finished = true;
        }
        if (finished) {
          await refreshProjectData(selectedProject.project_id);
        }
      } catch {
        // Ignore transient poll failure
      }
    }, 1500);

    return () => window.clearInterval(timer);
  }, [
    denseReconstructions,
    featureJobs,
    meshJobs,
    pointCloudJobs,
    reconstructions,
    refreshProjectData,
    selectedProject,
  ]);

  return (
    <WorkbenchContext.Provider
      value={{
        backendConnected,
        backendChecking,
        backendError,
        health,
        systemInfo,
        colmapStatus,
        hybridEngines,
        denseEngines,
        projects,
        projectsLoading,
        selectedProject,
        uploads,
        uploadsLoading,
        selectedUpload,
        reconstructions,
        latestReconstructionResult,
        reconstructionInputsMap,
        denseReconstructions,
        pointCloudJobs,
        meshJobs,
        featureJobs,
        latestFeatureReport,
        availableArtifacts,
        selectedArtifactId,
        selectedArtifact,
        setSelectedArtifactId,
        displayMode,
        setDisplayMode,
        showGrid,
        setShowGrid,
        showAxes,
        setShowAxes,
        showPrimaryLayer,
        setShowPrimaryLayer,
        pointSize,
        setPointSize,
        fitTrigger,
        triggerFitToObject,
        loadedGeometryStats,
        setLoadedGeometryStats,
        refreshSystemStatus,
        refreshProjects,
        selectProject,
        createNewProject,
        refreshProjectData,
        setSelectedUpload,
        removeUploadedFile,
        triggerReconstruction,
        triggerDenseReconstruction,
        triggerFeatureRecognition,
      }}
    >
      {children}
    </WorkbenchContext.Provider>
  );
}

export function useWorkbench(): WorkbenchContextValue {
  const ctx = useContext(WorkbenchContext);
  if (!ctx) {
    throw new Error("useWorkbench must be used inside WorkbenchProvider");
  }
  return ctx;
}
