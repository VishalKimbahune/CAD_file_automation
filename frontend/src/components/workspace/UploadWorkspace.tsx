import {
  AlertCircle,
  CheckCircle2,
  FileVideo,
  FolderPlus,
  Image as ImageIcon,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { extractApiError } from "../../api/client";
import { uploadProjectFiles } from "../../api/uploads";
import { useWorkbench } from "../../context/WorkbenchContext";
import { formatBytes, formatTimestamp } from "../../utils/format";
import {
  classifySupportedMedia,
  MAX_FILES_PER_REQUEST,
  type QueuedMediaItem,
} from "../../utils/uploadValidation";
import { PhotoGallery } from "./PhotoGallery";
import { Viewport3D } from "./Viewport3D";

interface UploadWorkspaceProps {
  mediaFilter?: "all" | "image" | "video";
  hideViewportTabs?: boolean;
}

export function UploadWorkspace({
  mediaFilter = "all",
  hideViewportTabs = false,
}: UploadWorkspaceProps) {
  const {
    selectedProject,
    createNewProject,
    uploads,
    uploadsLoading,
    selectedUpload,
    setSelectedUpload,
    removeUploadedFile,
    refreshProjectData,
  } = useWorkbench();

  const [activeTab, setActiveTab] = useState<"upload" | "viewport">("upload");
  const [queue, setQueue] = useState<QueuedMediaItem[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [validationMessages, setValidationMessages] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadBanner, setUploadBanner] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const [quickProjectName, setQuickProjectName] = useState("");
  const [creatingProject, setCreatingProject] = useState(false);
  const [deletingFileId, setDeletingFileId] = useState<string | null>(null);

  const imageInputRef = useRef<HTMLInputElement | null>(null);
  const videoInputRef = useRef<HTMLInputElement | null>(null);
  const mixedInputRef = useRef<HTMLInputElement | null>(null);
  const queueRef = useRef<QueuedMediaItem[]>([]);
  queueRef.current = queue;

  useEffect(() => {
    return () => {
      for (const item of queueRef.current) {
        if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
      }
    };
  }, []);

  const addFilesToQueue = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const incoming = Array.from(fileList);
    const errors: string[] = [];
    const accepted: QueuedMediaItem[] = [];

    for (const file of incoming) {
      if (queue.length + accepted.length >= MAX_FILES_PER_REQUEST) {
        errors.push(
          `Batch limit reached: maximum ${MAX_FILES_PER_REQUEST} files allowed per upload request.`
        );
        break;
      }

      const check = classifySupportedMedia(file);
      if (!check.valid) {
        errors.push(check.reason);
        continue;
      }

      const duplicate =
        queue.some((q) => q.file.name === file.name && q.file.size === file.size) ||
        accepted.some((q) => q.file.name === file.name && q.file.size === file.size);
      if (duplicate) {
        errors.push(`Skipped duplicate queued file '${file.name}'.`);
        continue;
      }

      accepted.push({
        localId: `${file.name}-${file.size}-${crypto.randomUUID()}`,
        file,
        mediaType: check.mediaType,
        extension: check.extension,
        previewUrl: check.mediaType === "image" ? URL.createObjectURL(file) : null,
        status: "pending",
      });
    }

    setValidationMessages(errors);
    if (accepted.length > 0) {
      setQueue((prev) => [...prev, ...accepted]);
      setUploadBanner(null);
    }
  };

  const removeFromQueue = (localId: string) => {
    setQueue((prev) => {
      const target = prev.find((item) => item.localId === localId);
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((item) => item.localId !== localId);
    });
  };

  const clearQueue = () => {
    for (const item of queue) {
      if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
    }
    setQueue([]);
    setValidationMessages([]);
    setUploadProgress(0);
  };

  const handleUploadAll = async () => {
    if (!selectedProject || queue.length === 0 || uploading) return;
    setUploading(true);
    setUploadProgress(0);
    setUploadBanner(null);
    setValidationMessages([]);
    setQueue((prev) => prev.map((item) => ({ ...item, status: "uploading", errorMessage: undefined })));

    try {
      const result = await uploadProjectFiles(
        selectedProject.project_id,
        queue.map((q) => q.file),
        (pct) => setUploadProgress(pct)
      );
      for (const item of queue) {
        if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
      }
      setQueue([]);
      setUploadProgress(100);
      setUploadBanner({
        type: "success",
        text: `Uploaded ${result.uploaded_count} file(s) to "${selectedProject.name}" in original quality.`,
      });
      await refreshProjectData(selectedProject.project_id);
    } catch (err) {
      const apiErr = extractApiError(err);
      setQueue((prev) =>
        prev.map((item) => ({ ...item, status: "error", errorMessage: apiErr.message }))
      );
      setUploadBanner({
        type: "error",
        text: apiErr.message,
      });
    } finally {
      setUploading(false);
    }
  };

  const handleQuickCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreatingProject(true);
    try {
      await createNewProject({
        name: quickProjectName.trim() || undefined,
      });
      setQuickProjectName("");
    } catch (err) {
      setUploadBanner({ type: "error", text: extractApiError(err).message });
    } finally {
      setCreatingProject(false);
    }
  };

  const handleDeleteUploaded = async (fileId: string) => {
    setDeletingFileId(fileId);
    try {
      await removeUploadedFile(fileId);
    } catch (err) {
      setUploadBanner({ type: "error", text: extractApiError(err).message });
    } finally {
      setDeletingFileId(null);
    }
  };

  const filteredUploads = uploads.filter((item) =>
    mediaFilter === "all" ? true : item.media_type === mediaFilter
  );

  const heading =
    mediaFilter === "image"
      ? "Input Images"
      : mediaFilter === "video"
        ? "Input Videos"
        : "Media Upload Workspace";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cad-border pb-3">
        <div>
          <h1 className="text-sm font-semibold tracking-wide text-cad-text uppercase">
            {heading}
          </h1>
          <p className="text-xs text-cad-muted">
            Upload original-resolution photographs (JPG, JPEG, PNG, WEBP) and videos (MP4, MOV, AVI).
          </p>
        </div>

        {!hideViewportTabs && (
          <div className="flex border border-cad-border bg-cad-panel text-xs">
            <button
              type="button"
              onClick={() => setActiveTab("upload")}
              className={`px-3 py-1.5 font-medium ${
                activeTab === "upload"
                  ? "bg-cad-accent text-white"
                  : "text-cad-muted hover:text-cad-text"
              }`}
            >
              Upload Workspace
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("viewport")}
              className={`px-3 py-1.5 font-medium ${
                activeTab === "viewport"
                  ? "bg-cad-accent text-white"
                  : "text-cad-muted hover:text-cad-text"
              }`}
            >
              3D Viewport
            </button>
          </div>
        )}
      </div>

      {activeTab === "viewport" && !hideViewportTabs ? (
        <Viewport3D />
      ) : !selectedProject ? (
        <div className="border border-cad-border bg-cad-panel p-5">
          <div className="mb-3 flex items-center gap-2 text-sm font-medium text-cad-text">
            <FolderPlus className="h-4 w-4 text-cad-accent" />
            <span>Create a Project to Begin Uploading</span>
          </div>
          <p className="mb-4 text-xs text-cad-muted">
            Uploaded photographs and videos are isolated per project workspace. Create your first
            project below or open an existing project from the Projects view.
          </p>
          <form onSubmit={handleQuickCreateProject} className="flex max-w-md gap-2">
            <input
              type="text"
              value={quickProjectName}
              onChange={(e) => setQuickProjectName(e.target.value)}
              placeholder="Project name (optional, e.g. Mechanical Bracket)"
              className="flex-1 border border-cad-border bg-cad-surface px-3 py-1.5 text-xs text-cad-text placeholder:text-cad-muted focus:border-cad-accent focus:outline-none"
            />
            <button
              type="submit"
              disabled={creatingProject}
              className="bg-cad-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
            >
              {creatingProject ? "Creating..." : "Create Project"}
            </button>
          </form>
        </div>
      ) : (
        <>
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              addFilesToQueue(e.dataTransfer.files);
            }}
            className={`border border-dashed p-6 text-center transition-colors ${
              dragActive
                ? "border-cad-accent bg-cad-surface"
                : "border-cad-border bg-cad-panel"
            }`}
          >
            <Upload className="mx-auto mb-2 h-6 w-6 text-cad-muted" />
            <div className="text-xs font-medium text-cad-text">
              Drag and drop photographs or videos here
            </div>
            <div className="mt-1 font-mono text-[11px] text-cad-muted">
              Original files preserved (no client compression) | Max 100 MB/file | Max 50 files/batch
            </div>

            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {mediaFilter !== "video" && (
                <button
                  type="button"
                  onClick={() => imageInputRef.current?.click()}
                  className="border border-cad-border bg-cad-surface px-3 py-1.5 text-xs font-medium text-cad-text hover:bg-cad-elevated"
                >
                  Select Images (.jpg, .png, .webp)
                </button>
              )}
              {mediaFilter !== "image" && (
                <button
                  type="button"
                  onClick={() => videoInputRef.current?.click()}
                  className="border border-cad-border bg-cad-surface px-3 py-1.5 text-xs font-medium text-cad-text hover:bg-cad-elevated"
                >
                  Select Videos (.mp4, .mov, .avi)
                </button>
              )}
              {mediaFilter === "all" && (
                <button
                  type="button"
                  onClick={() => mixedInputRef.current?.click()}
                  className="bg-cad-accent px-3 py-1.5 text-xs font-medium text-white hover:bg-cad-accentHover"
                >
                  Select Mixed Media
                </button>
              )}
            </div>

            <input
              ref={imageInputRef}
              type="file"
              multiple
              accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
              onChange={(e) => {
                addFilesToQueue(e.target.files);
                e.target.value = "";
              }}
              className="hidden"
            />
            <input
              ref={videoInputRef}
              type="file"
              multiple
              accept=".mp4,.mov,.avi,video/mp4,video/quicktime,video/x-msvideo"
              onChange={(e) => {
                addFilesToQueue(e.target.files);
                e.target.value = "";
              }}
              className="hidden"
            />
            <input
              ref={mixedInputRef}
              type="file"
              multiple
              accept=".jpg,.jpeg,.png,.webp,.mp4,.mov,.avi"
              onChange={(e) => {
                addFilesToQueue(e.target.files);
                e.target.value = "";
              }}
              className="hidden"
            />
          </div>

          {validationMessages.length > 0 && (
            <div className="space-y-1 border border-amber-800/80 bg-amber-950/30 p-3 text-xs text-amber-200">
              {validationMessages.map((msg, idx) => (
                <div key={idx} className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                  <span>{msg}</span>
                </div>
              ))}
            </div>
          )}

          {uploadBanner && (
            <div
              className={`flex items-center gap-2 border p-3 text-xs ${
                uploadBanner.type === "success"
                  ? "border-emerald-800/80 bg-emerald-950/30 text-emerald-200"
                  : "border-red-800/80 bg-red-950/30 text-red-200"
              }`}
            >
              {uploadBanner.type === "success" ? (
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
              ) : (
                <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
              )}
              <span>{uploadBanner.text}</span>
            </div>
          )}

          {queue.length > 0 && (
            <section className="border border-cad-border bg-cad-panel">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cad-border px-3 py-2">
                <div className="text-xs font-semibold uppercase">
                  Pending Upload Queue ({queue.length} file{queue.length === 1 ? "" : "s"})
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={clearQueue}
                    disabled={uploading}
                    className="border border-cad-border bg-cad-surface px-2.5 py-1 text-xs text-cad-muted hover:text-cad-text disabled:opacity-50"
                  >
                    Clear Queue
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleUploadAll()}
                    disabled={uploading}
                    className="bg-cad-accent px-3 py-1 text-xs font-medium text-white hover:bg-cad-accentHover disabled:opacity-50"
                  >
                    {uploading ? `Uploading (${uploadProgress}%)` : "Upload Files"}
                  </button>
                </div>
              </div>

              {uploading && (
                <div className="h-1.5 w-full bg-cad-surface">
                  <div
                    className="h-full bg-cad-accent transition-all duration-150"
                    style={{ width: `${uploadProgress}%` }}
                  />
                </div>
              )}

              <div className="grid grid-cols-1 gap-2 p-3 sm:grid-cols-2 lg:grid-cols-3">
                {queue.map((item) => (
                  <div
                    key={item.localId}
                    className="flex items-center gap-2.5 border border-cad-border bg-cad-surface p-2"
                  >
                    {item.previewUrl ? (
                      <img
                        src={item.previewUrl}
                        alt={item.file.name}
                        className="h-12 w-12 shrink-0 border border-cad-border object-cover"
                      />
                    ) : (
                      <div className="flex h-12 w-12 shrink-0 items-center justify-center border border-cad-border bg-cad-panel">
                        <FileVideo className="h-5 w-5 text-cad-muted" />
                      </div>
                    )}

                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-medium text-cad-text" title={item.file.name}>
                        {item.file.name}
                      </div>
                      <div className="mt-0.5 font-mono text-[11px] text-cad-muted">
                        {item.extension.toUpperCase().replace(".", "")} | {formatBytes(item.file.size)}
                      </div>
                      <div className="mt-0.5 font-mono text-[10px]">
                        {item.status === "pending" && <span className="text-cad-muted">Ready</span>}
                        {item.status === "uploading" && (
                          <span className="text-blue-400">Uploading...</span>
                        )}
                        {item.status === "error" && (
                          <span className="text-red-400">Failed</span>
                        )}
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => removeFromQueue(item.localId)}
                      disabled={uploading}
                      title="Remove from queue"
                      className="p-1 text-cad-muted hover:text-cad-text disabled:opacity-50"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </section>
          )}

          <section className="border border-cad-border bg-cad-panel">
            <div className="flex items-center justify-between border-b border-cad-border px-3 py-2">
              <div className="text-xs font-semibold uppercase">
                Uploaded Project Files ({filteredUploads.length})
              </div>
              <div className="font-mono text-[11px] text-cad-muted">
                Images: {selectedProject.image_count} | Videos: {selectedProject.video_count}
              </div>
            </div>

            {uploadsLoading ? (
              <div className="p-4 text-xs text-cad-muted">Loading project uploads...</div>
            ) : filteredUploads.length === 0 ? (
              <div className="p-6 text-center text-xs text-cad-muted">
                No {mediaFilter === "all" ? "files" : `${mediaFilter}s`} uploaded to this project yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-cad-border bg-cad-surface text-[11px] text-cad-muted uppercase">
                      <th className="px-3 py-2 font-medium">Filename</th>
                      <th className="px-3 py-2 font-medium">Type</th>
                      <th className="px-3 py-2 font-medium">MIME</th>
                      <th className="px-3 py-2 font-medium">Size</th>
                      <th className="px-3 py-2 font-medium">Uploaded</th>
                      <th className="px-3 py-2 text-right font-medium">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-cad-border">
                    {filteredUploads.map((file) => {
                      const isSelected = selectedUpload?.file_id === file.file_id;
                      return (
                        <tr
                          key={file.file_id}
                          onClick={() => setSelectedUpload(file)}
                          className={`cursor-pointer ${
                            isSelected ? "bg-cad-elevated/70" : "hover:bg-cad-surface/60"
                          }`}
                        >
                          <td className="px-3 py-2 font-medium text-cad-text">
                            <span className="flex items-center gap-2">
                              {file.media_type === "image" ? (
                                <ImageIcon className="h-3.5 w-3.5 shrink-0 text-cad-accent" />
                              ) : (
                                <FileVideo className="h-3.5 w-3.5 shrink-0 text-cad-muted" />
                              )}
                              <span className="truncate max-w-[220px]" title={file.original_filename}>
                                {file.original_filename}
                              </span>
                            </span>
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] uppercase text-cad-muted">
                            {file.media_type}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                            {file.content_type}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px]">
                            {formatBytes(file.file_size)}
                          </td>
                          <td className="px-3 py-2 font-mono text-[11px] text-cad-muted">
                            {formatTimestamp(file.uploaded_at)}
                          </td>
                          <td className="px-3 py-2 text-right">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleDeleteUploaded(file.file_id);
                              }}
                              disabled={deletingFileId === file.file_id}
                              title="Delete uploaded file"
                              className="inline-flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] text-cad-muted hover:border-red-800 hover:text-red-300 disabled:opacity-50"
                            >
                              <Trash2 className="h-3 w-3" />
                              <span>Delete</span>
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {mediaFilter === "image" && <PhotoGallery />}
        </>
      )}
    </div>
  );
}
