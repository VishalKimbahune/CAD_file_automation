import { API_BASE_URL, apiClient, extractApiError } from "./client";
import type {
  DeleteUploadResponse,
  UploadBatchResponse,
  UploadListResponse,
} from "./types";

export function getUploadFileUrl(
  projectId: string,
  fileId: string,
  download = false
): string {
  const suffix = download ? "?download=true" : "";
  return `${API_BASE_URL}/api/v1/projects/${projectId}/uploads/${fileId}/file${suffix}`;
}

export async function uploadProjectFiles(
  projectId: string,
  files: File[],
  onProgress?: (percent: number) => void
): Promise<UploadBatchResponse> {
  const formData = new FormData();
  for (const file of files) {
    // Append original File objects directly without compression or re-encoding.
    formData.append("files", file, file.name);
  }

  try {
    const { data } = await apiClient.post<UploadBatchResponse>(
      `/api/v1/projects/${projectId}/uploads`,
      formData,
      {
        timeout: 0,
        onUploadProgress: (event) => {
          if (onProgress && event.total && event.total > 0) {
            onProgress(Math.min(100, Math.round((event.loaded * 100) / event.total)));
          }
        },
      }
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function listProjectUploads(projectId: string): Promise<UploadListResponse> {
  try {
    const { data } = await apiClient.get<UploadListResponse>(
      `/api/v1/projects/${projectId}/uploads`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function deleteProjectUpload(
  projectId: string,
  fileId: string
): Promise<DeleteUploadResponse> {
  try {
    const { data } = await apiClient.delete<DeleteUploadResponse>(
      `/api/v1/projects/${projectId}/uploads/${fileId}`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
