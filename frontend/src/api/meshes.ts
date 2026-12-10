import { API_BASE_URL, apiClient, extractApiError } from "./client";
import type { MeshJobListResponse, MeshJobResponse } from "./types";

export function getMeshFileUrl(
  projectId: string,
  jobId: string,
  variant: "optimized" | "raw" | "glb" | "stl" = "optimized"
): string {
  return `${API_BASE_URL}/api/v1/projects/${projectId}/meshes/${jobId}/file?variant=${variant}`;
}

export async function createMeshFromPointCloudJob(
  projectId: string,
  sourcePointCloudJobId: string,
  algorithm: "poisson" | "ball_pivoting" | "alpha_shape" = "poisson"
): Promise<MeshJobResponse> {
  const formData = new FormData();
  formData.append("source_pointcloud_job_id", sourcePointCloudJobId);
  formData.append("algorithm", algorithm);
  formData.append("export_preview_glb", "true");
  try {
    const { data } = await apiClient.post<MeshJobResponse>(
      `/api/v1/projects/${projectId}/meshes`,
      formData
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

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
