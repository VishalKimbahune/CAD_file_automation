import { apiClient, extractApiError } from "./client";
import type {
  FeatureRecognitionJobListResponse,
  FeatureRecognitionJobResponse,
  FeatureRecognitionReportResponse,
  FeatureRecognitionRequest,
} from "./types";

export async function startFeatureRecognition(
  projectId: string,
  payload: FeatureRecognitionRequest
): Promise<FeatureRecognitionJobResponse> {
  try {
    const { data } = await apiClient.post<FeatureRecognitionJobResponse>(
      `/api/v1/projects/${projectId}/features`,
      payload
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function listFeatureJobs(
  projectId: string
): Promise<FeatureRecognitionJobListResponse> {
  try {
    const { data } = await apiClient.get<FeatureRecognitionJobListResponse>(
      `/api/v1/projects/${projectId}/features`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getFeatureJob(
  projectId: string,
  jobId: string
): Promise<FeatureRecognitionJobResponse> {
  try {
    const { data } = await apiClient.get<FeatureRecognitionJobResponse>(
      `/api/v1/projects/${projectId}/features/${jobId}`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getFeatureReport(
  projectId: string,
  jobId: string
): Promise<FeatureRecognitionReportResponse> {
  try {
    const { data } = await apiClient.get<FeatureRecognitionReportResponse>(
      `/api/v1/projects/${projectId}/features/${jobId}/report`
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
