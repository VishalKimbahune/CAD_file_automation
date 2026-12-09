export const SUPPORTED_IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp"] as const;
export const SUPPORTED_VIDEO_EXTENSIONS = [".mp4", ".mov", ".avi"] as const;
export const MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024; // 100 MB (matches backend default)
export const MAX_FILES_PER_REQUEST = 50; // matches backend default

export interface QueuedMediaItem {
  localId: string;
  file: File;
  mediaType: "image" | "video";
  extension: string;
  previewUrl: string | null;
  status: "pending" | "uploading" | "uploaded" | "error";
  errorMessage?: string;
}

export function getExtension(filename: string): string {
  const idx = filename.lastIndexOf(".");
  return idx >= 0 ? filename.slice(idx).toLowerCase() : "";
}

export function classifySupportedMedia(
  file: File
): { valid: true; mediaType: "image" | "video"; extension: string } | { valid: false; reason: string } {
  const ext = getExtension(file.name);
  const isImage = (SUPPORTED_IMAGE_EXTENSIONS as readonly string[]).includes(ext);
  const isVideo = (SUPPORTED_VIDEO_EXTENSIONS as readonly string[]).includes(ext);

  if (!isImage && !isVideo) {
    return {
      valid: false,
      reason: `Unsupported file '${file.name}'. Allowed images: JPG, JPEG, PNG, WEBP. Allowed videos: MP4, MOV, AVI.`,
    };
  }
  if (file.size === 0) {
    return {
      valid: false,
      reason: `File '${file.name}' is empty (0 bytes) and cannot be uploaded.`,
    };
  }
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return {
      valid: false,
      reason: `File '${file.name}' exceeds the 100 MB maximum file size limit.`,
    };
  }

  return {
    valid: true,
    mediaType: isImage ? "image" : "video",
    extension: ext,
  };
}
