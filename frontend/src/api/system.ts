import { apiClient, extractApiError } from "./client";
import type {
  ColmapStatusResponse,
  DenseEnginesStatusResponse,
  HealthResponse,
  HybridEnginesStatusResponse,
  MeshAlgorithmInfo,
  SystemInfoResponse,
} from "./types";

export async function getHealth(): Promise<HealthResponse> {
  try {
    const { data } = await apiClient.get<HealthResponse>("/health");
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getSystemInfo(): Promise<SystemInfoResponse> {
  try {
    const { data } = await apiClient.get<SystemInfoResponse>("/api/v1/system/info");
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getColmapStatus(): Promise<ColmapStatusResponse> {
  try {
    const { data } = await apiClient.get<ColmapStatusResponse>("/api/v1/system/colmap-status");
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getHybridEngines(): Promise<HybridEnginesStatusResponse> {
  try {
    const { data } = await apiClient.get<HybridEnginesStatusResponse>("/api/v1/system/engines");
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getMeshAlgorithms(): Promise<MeshAlgorithmInfo[]> {
  try {
    const { data } = await apiClient.get<MeshAlgorithmInfo[]>("/api/v1/system/mesh-algorithms");
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}

export async function getDenseEngines(): Promise<DenseEnginesStatusResponse> {
  try {
    const { data } = await apiClient.get<DenseEnginesStatusResponse>(
      "/api/v1/system/dense-engines"
    );
    return data;
  } catch (err) {
    throw extractApiError(err);
  }
}
