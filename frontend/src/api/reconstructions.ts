import { API_BASE_URL, apiClient, extractApiError } from "./client";
import type {
  ArchitecturalRoomReport,
  PreparedImagesListResponse,
  ReconstructionEngineType,
  ReconstructionInputsSummary,
  ReconstructionJobListResponse,
  ReconstructionJobResponse,
  ReconstructionLogsResponse,
  ReconstructionMediaAnalysisResponse,
  ReconstructionResultResponse,
} from "./types";

export function getReconstructionSparsePlyUrl(projectId: string, jobId: string): string {
  return `${API_BASE_URL}/api/v1/projects/${projectId}/reconstructions/${jobId}/sparse-ply`;
}

export async function getReconstructionInputs(
  projectId: string,
  jobId: string
): Promise<ReconstructionInputsSummary> {
  try {
    const { data } = await apiClient.get<ReconstructionInputsSummary>(
      `/api/v1/projects/${projectId}/reconstructions/${jobId}/inputs`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function startReconstruction(
  projectId: string,
  engine?: ReconstructionEngineType
): Promise<ReconstructionJobResponse> {
  try {
    const { data } = await apiClient.post<ReconstructionJobResponse>(
      `/api/v1/projects/${projectId}/reconstructions`,
      engine ? { engine } : {}
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function listReconstructions(
  projectId: string
): Promise<ReconstructionJobListResponse> {
  try {
    const { data } = await apiClient.get<ReconstructionJobListResponse>(
      `/api/v1/projects/${projectId}/reconstructions`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getReconstructionJob(
  projectId: string,
  jobId: string
): Promise<ReconstructionJobResponse> {
  try {
    const { data } = await apiClient.get<ReconstructionJobResponse>(
      `/api/v1/projects/${projectId}/reconstructions/${jobId}`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getReconstructionResult(
  projectId: string,
  jobId: string
): Promise<ReconstructionResultResponse> {
  try {
    const { data } = await apiClient.get<ReconstructionResultResponse>(
      `/api/v1/projects/${projectId}/reconstructions/${jobId}/result`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function listPreparedImages(
  projectId: string,
  jobId: string
): Promise<PreparedImagesListResponse> {
  try {
    const { data } = await apiClient.get<PreparedImagesListResponse>(
      `/api/v1/projects/${projectId}/reconstructions/${jobId}/prepared-images`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export function getPreparedImageUrl(
  projectId: string,
  jobId: string,
  filename: string,
  thumbnail = false
): string {
  const qs = thumbnail ? "?thumbnail=true" : "";
  return `${API_BASE_URL}/api/v1/projects/${projectId}/reconstructions/${jobId}/prepared-images/${encodeURIComponent(filename)}${qs}`;
}

export async function getReconstructionMediaAnalysis(
  projectId: string,
  jobId: string
): Promise<ReconstructionMediaAnalysisResponse> {
  try {
    const { data } = await apiClient.get<ReconstructionMediaAnalysisResponse>(
      `/api/v1/projects/${projectId}/reconstructions/${jobId}/media-analysis`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getArchitecturalRoomReport(
  projectId: string,
  jobId: string
): Promise<ArchitecturalRoomReport> {
  try {
    const { data } = await apiClient.get<ArchitecturalRoomReport>(
      `/api/v1/projects/${projectId}/reconstructions/${jobId}/architectural-report`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getReconstructionLogs(
  projectId: string,
  jobId: string
): Promise<ReconstructionLogsResponse> {
  try {
    const { data } = await apiClient.get<ReconstructionLogsResponse>(
      `/api/v1/projects/${projectId}/reconstructions/${jobId}/logs`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
