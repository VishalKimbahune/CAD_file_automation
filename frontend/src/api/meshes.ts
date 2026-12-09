import { apiClient, extractApiError } from "./client";
import type { MeshJobListResponse, MeshJobResponse } from "./types";

export async function listMeshJobs(projectId: string): Promise<MeshJobListResponse> {
  try {
    const { data } = await apiClient.get<MeshJobListResponse>(
      `/api/v1/projects/${projectId}/meshes`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getMeshJob(
  projectId: string,
  jobId: string
): Promise<MeshJobResponse> {
  try {
    const { data } = await apiClient.get<MeshJobResponse>(
      `/api/v1/projects/${projectId}/meshes/${jobId}`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
