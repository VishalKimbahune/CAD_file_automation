import { apiClient, extractApiError } from "./client";
import type {
  ReconstructionEngineType,
  ReconstructionJobListResponse,
  ReconstructionJobResponse,
  ReconstructionResultResponse,
} from "./types";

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
