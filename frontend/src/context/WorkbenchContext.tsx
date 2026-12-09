import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { extractApiError } from "../api/client";
import { getFeatureJob, listFeatureJobs, startFeatureRecognition } from "../api/features";
import { listMeshJobs } from "../api/meshes";
import { listPointCloudJobs } from "../api/pointclouds";
import { createProject, getProject, listProjects } from "../api/projects";
import {
  getReconstructionJob,
  getReconstructionResult,
  listReconstructions,
  startReconstruction,
} from "../api/reconstructions";
import { getColmapStatus, getHealth, getHybridEngines, getSystemInfo } from "../api/system";
import { deleteProjectUpload, listProjectUploads } from "../api/uploads";
import type {
  ColmapStatusResponse,
  FeatureRecognitionJobResponse,
  FeatureRecognitionOptions,
  HealthResponse,
  HybridEnginesStatusResponse,
  MeshJobResponse,
  PointCloudJobResponse,
  ProjectCreateRequest,
  ProjectResponse,
  ReconstructionEngineType,
  ReconstructionJobResponse,
  ReconstructionResultResponse,
  SystemInfoResponse,
  UploadMetadataResponse,
} from "../api/types";

const ACTIVE_RECON_STATUSES = new Set([
  "queued",
  "preparing",
  "feature_extraction",
  "feature_matching",
  "sparse_reconstruction",
]);

const ACTIVE_FEATURE_STATUSES = new Set(["queued", "processing"]);

interface WorkbenchContextValue {
  backendConnected: boolean;
  backendChecking: boolean;
  backendError: string | null;
  health: HealthResponse | null;
  systemInfo: SystemInfoResponse | null;
  colmapStatus: ColmapStatusResponse | null;
  hybridEngines: HybridEnginesStatusResponse | null;
  projects: ProjectResponse[];
  projectsLoading: boolean;
  selectedProject: ProjectResponse | null;
  uploads: UploadMetadataResponse[];
  uploadsLoading: boolean;
  selectedUpload: UploadMetadataResponse | null;
  reconstructions: ReconstructionJobResponse[];
  latestReconstructionResult: ReconstructionResultResponse | null;
  pointCloudJobs: PointCloudJobResponse[];
  meshJobs: MeshJobResponse[];
  featureJobs: FeatureRecognitionJobResponse[];
  refreshSystemStatus: () => Promise<void>;
  refreshProjects: () => Promise<void>;
  selectProject: (projectId: string) => Promise<void>;
  createNewProject: (payload?: ProjectCreateRequest) => Promise<ProjectResponse>;
  refreshProjectData: (projectId?: string) => Promise<void>;
  setSelectedUpload: (file: UploadMetadataResponse | null) => void;
  removeUploadedFile: (fileId: string) => Promise<void>;
  triggerReconstruction: (engine?: ReconstructionEngineType) => Promise<ReconstructionJobResponse>;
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

  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(false);
  const [selectedProject, setSelectedProject] = useState<ProjectResponse | null>(null);

  const [uploads, setUploads] = useState<UploadMetadataResponse[]>([]);
  const [uploadsLoading, setUploadsLoading] = useState(false);
  const [selectedUpload, setSelectedUpload] = useState<UploadMetadataResponse | null>(null);

  const [reconstructions, setReconstructions] = useState<ReconstructionJobResponse[]>([]);
  const [latestReconstructionResult, setLatestReconstructionResult] =
    useState<ReconstructionResultResponse | null>(null);
  const [pointCloudJobs, setPointCloudJobs] = useState<PointCloudJobResponse[]>([]);
  const [meshJobs, setMeshJobs] = useState<MeshJobResponse[]>([]);
  const [featureJobs, setFeatureJobs] = useState<FeatureRecognitionJobResponse[]>([]);

  const refreshSystemStatus = useCallback(async () => {
    setBackendChecking(true);
    try {
      const [h, info, colmap, engines] = await Promise.all([
        getHealth(),
        getSystemInfo(),
        getColmapStatus(),
        getHybridEngines(),
      ]);
      setHealth(h);
      setSystemInfo(info);
      setColmapStatus(colmap);
      setHybridEngines(engines);
      setBackendConnected(true);
      setBackendError(null);
    } catch (err) {
      const apiErr = extractApiError(err);
      setBackendConnected(false);
      setBackendError(apiErr.message);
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
        const [proj, upList, reconList, pcdList, meshList, featList] = await Promise.all([
          getProject(targetId),
          listProjectUploads(targetId),
          listReconstructions(targetId),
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
        setPointCloudJobs(pcdList.jobs);
        setMeshJobs(meshList.jobs);
        setFeatureJobs(featList.jobs);

        const latestCompleted = reconList.jobs.find((j) => j.status === "completed");
        if (latestCompleted) {
          try {
            const res = await getReconstructionResult(targetId, latestCompleted.job_id);
            setLatestReconstructionResult(res);
          } catch {
            setLatestReconstructionResult(null);
          }
        } else {
          setLatestReconstructionResult(null);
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
        setPointCloudJobs([]);
        setMeshJobs([]);
        setFeatureJobs([]);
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
      await refreshProjectData(projectId);
    },
    [refreshProjectData]
  );

  const createNewProject = useCallback(
    async (payload?: ProjectCreateRequest) => {
      const created = await createProject(payload);
      setProjects((prev) => [created, ...prev]);
      setSelectedProject(created);
      setUploads([]);
      setSelectedUpload(null);
      setReconstructions([]);
      setLatestReconstructionResult(null);
      setPointCloudJobs([]);
      setMeshJobs([]);
      setFeatureJobs([]);
      return created;
    },
    []
  );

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

  useEffect(() => {
    void (async () => {
      await refreshSystemStatus();
      await refreshProjects();
    })();
    // Initial load only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Poll active reconstruction job without fabricating progress
  useEffect(() => {
    if (!selectedProject) return;
    const activeJob = reconstructions.find((j) => ACTIVE_RECON_STATUSES.has(j.status));
    if (!activeJob) return;

    const timer = window.setInterval(async () => {
      try {
        const updated = await getReconstructionJob(selectedProject.project_id, activeJob.job_id);
        setReconstructions((prev) =>
          prev.map((j) => (j.job_id === updated.job_id ? updated : j))
        );
        if (!ACTIVE_RECON_STATUSES.has(updated.status)) {
          await refreshProjectData(selectedProject.project_id);
        }
      } catch {
        // Ignore transient poll failure
      }
    }, 2000);

    return () => window.clearInterval(timer);
  }, [reconstructions, refreshProjectData, selectedProject]);

  // Poll active feature recognition job without fabricating progress
  useEffect(() => {
    if (!selectedProject) return;
    const activeFeatureJob = featureJobs.find((j) => ACTIVE_FEATURE_STATUSES.has(j.status));
    if (!activeFeatureJob) return;

    const timer = window.setInterval(async () => {
      try {
        const updated = await getFeatureJob(
          selectedProject.project_id,
          activeFeatureJob.job_id
        );
        setFeatureJobs((prev) =>
          prev.map((j) => (j.job_id === updated.job_id ? updated : j))
        );
        if (!ACTIVE_FEATURE_STATUSES.has(updated.status)) {
          await refreshProjectData(selectedProject.project_id);
        }
      } catch {
        // Ignore transient poll failure
      }
    }, 1500);

    return () => window.clearInterval(timer);
  }, [featureJobs, refreshProjectData, selectedProject]);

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
        projects,
        projectsLoading,
        selectedProject,
        uploads,
        uploadsLoading,
        selectedUpload,
        reconstructions,
        latestReconstructionResult,
        pointCloudJobs,
        meshJobs,
        featureJobs,
        refreshSystemStatus,
        refreshProjects,
        selectProject,
        createNewProject,
        refreshProjectData,
        setSelectedUpload,
        removeUploadedFile,
        triggerReconstruction,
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
