import { API_BASE_URL, apiClient, extractApiError } from "./client";
import type { PointCloudJobListResponse, PointCloudJobResponse } from "./types";

export function getPointCloudFileUrl(projectId: string, jobId: string): string {
  return `${API_BASE_URL}/api/v1/projects/${projectId}/point-clouds/${jobId}/file`;
}

export async function processPointCloudFile(
  projectId: string,
  file: File,
  options?: {
    enable_voxel_downsampling?: boolean;
    voxel_size?: number;
    enable_statistical_outlier_removal?: boolean;
    estimate_normals?: boolean;
  }
): Promise<PointCloudJobResponse> {
  const formData = new FormData();
  formData.append("file", file, file.name);
  if (options?.enable_voxel_downsampling !== undefined) {
    formData.append("enable_voxel_downsampling", String(options.enable_voxel_downsampling));
  }
  if (options?.voxel_size !== undefined) {
    formData.append("voxel_size", String(options.voxel_size));
  }
  if (options?.enable_statistical_outlier_removal !== undefined) {
    formData.append(
      "enable_statistical_outlier_removal",
      String(options.enable_statistical_outlier_removal)
    );
  }
  if (options?.estimate_normals !== undefined) {
    formData.append("estimate_normals", String(options.estimate_normals));
  }

  try {
    const { data } = await apiClient.post<PointCloudJobResponse>(
      `/api/v1/projects/${projectId}/point-clouds`,
      formData
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function listPointCloudJobs(
  projectId: string
): Promise<PointCloudJobListResponse> {
  try {
    const { data } = await apiClient.get<PointCloudJobListResponse>(
      `/api/v1/projects/${projectId}/point-clouds`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getPointCloudJob(
  projectId: string,
  jobId: string
): Promise<PointCloudJobResponse> {
  try {
    const { data } = await apiClient.get<PointCloudJobResponse>(
      `/api/v1/projects/${projectId}/point-clouds/${jobId}`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
