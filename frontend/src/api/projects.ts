import { apiClient, extractApiError } from "./client";
import type {
  ProjectCreateRequest,
  ProjectListResponse,
  ProjectResponse,
} from "./types";

export async function listProjects(): Promise<ProjectListResponse> {
  try {
    const { data } = await apiClient.get<ProjectListResponse>("/api/v1/projects");
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function createProject(
  payload?: ProjectCreateRequest
): Promise<ProjectResponse> {
  try {
    const { data } = await apiClient.post<ProjectResponse>(
      "/api/v1/projects",
      payload ?? {}
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getProject(projectId: string): Promise<ProjectResponse> {
  try {
    const { data } = await apiClient.get<ProjectResponse>(
      `/api/v1/projects/${projectId}`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
