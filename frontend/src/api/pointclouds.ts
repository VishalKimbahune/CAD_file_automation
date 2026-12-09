import { apiClient, extractApiError } from "./client";
import type { PointCloudJobListResponse, PointCloudJobResponse } from "./types";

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
