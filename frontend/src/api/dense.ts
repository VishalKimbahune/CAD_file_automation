import { API_BASE_URL, apiClient, extractApiError } from "./client";
import type {
  DenseReconstructionCreateRequest,
  DenseReconstructionJobListResponse,
  DenseReconstructionJobResponse,
  SparseReadinessAssessment,
} from "./types";

export function getDenseFileUrl(projectId: string, jobId: string): string {
  return `${API_BASE_URL}/api/v1/projects/${projectId}/dense-reconstructions/${jobId}/file`;
}

export async function getSparseDenseReadiness(
  projectId: string,
  reconstructionJobId: string,
  params?: { min_registered_cameras?: number; min_sparse_points?: number }
): Promise<SparseReadinessAssessment> {
  try {
    const { data } = await apiClient.get<SparseReadinessAssessment>(
      `/api/v1/projects/${projectId}/reconstructions/${reconstructionJobId}/dense-readiness`,
      { params }
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function startDenseReconstruction(
  projectId: string,
  payload: DenseReconstructionCreateRequest
): Promise<DenseReconstructionJobResponse> {
  try {
    const { data } = await apiClient.post<DenseReconstructionJobResponse>(
      `/api/v1/projects/${projectId}/dense-reconstructions`,
      payload
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function listDenseReconstructions(
  projectId: string
): Promise<DenseReconstructionJobListResponse> {
  try {
    const { data } = await apiClient.get<DenseReconstructionJobListResponse>(
      `/api/v1/projects/${projectId}/dense-reconstructions`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getDenseReconstructionJob(
  projectId: string,
  jobId: string
): Promise<DenseReconstructionJobResponse> {
  try {
    const { data } = await apiClient.get<DenseReconstructionJobResponse>(
      `/api/v1/projects/${projectId}/dense-reconstructions/${jobId}`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
