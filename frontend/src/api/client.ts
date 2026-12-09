import axios, { AxiosError } from "axios";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.trim() || "http://127.0.0.1:8000";

export class ApiClientError extends Error {
  readonly status: number | null;
  readonly isNetworkError: boolean;

  constructor(message: string, status: number | null = null, isNetworkError = false) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.isNetworkError = isNetworkError;
  }
}

export function extractApiError(error: unknown): ApiClientError {
  if (error instanceof ApiClientError) {
    return error;
  }
  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<{ detail?: unknown }>;
    if (!axiosErr.response) {
      return new ApiClientError(
        `Cannot reach backend API at ${API_BASE_URL}. Verify the FastAPI server is running.`,
        null,
        true
      );
    }
    const status = axiosErr.response.status;
    const detail = axiosErr.response.data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => (typeof d === "object" && d && "msg" in d ? String(d.msg) : String(d))).join("; ")
          : `Request failed with HTTP ${status}.`;
    return new ApiClientError(message, status, false);
  }
  return new ApiClientError(
    error instanceof Error ? error.message : "Unexpected client error."
  );
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 60000,
});
