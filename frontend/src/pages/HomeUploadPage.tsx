import {
  AlertCircle,
  ArrowRight,
  FileVideo,
  Image as ImageIcon,
  Layers,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { extractApiError } from "../api/client";
import { startReconstruction } from "../api/reconstructions";
import { uploadProjectFiles } from "../api/uploads";
import { useWorkbench } from "../context/WorkbenchContext";
import { formatBytes } from "../utils/format";
import {
  classifySupportedMedia,
  MAX_FILES_PER_REQUEST,
  type QueuedMediaItem,
} from "../utils/uploadValidation";

type SubjectHint = "auto" | "object" | "room";

export function HomeUploadPage() {
  const {
    projects,
    colmapStatus,
    backendConnected,
    createNewProject,
    refreshProjectData,
    selectProject,
  } = useWorkbench();
  const navigate = useNavigate();

  const [projectName, setProjectName] = useState("");
  const [subjectHint, setSubjectHint] = useState<SubjectHint>("auto");
  const [queue, setQueue] = useState<QueuedMediaItem[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [validationMessages, setValidationMessages] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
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
        errors.push(`Maximum ${MAX_FILES_PER_REQUEST} files can be uploaded per batch.`);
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
        errors.push(`Skipped duplicate file "${file.name}".`);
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
      setErrorMessage(null);
    }
  };

  const removeFromQueue = (localId: string) => {
    setQueue((prev) => {
      const target = prev.find((item) => item.localId === localId);
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((item) => item.localId !== localId);
    });
  };

  const handleUploadAndStart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || queue.length === 0) return;

    setSubmitting(true);
    setUploadProgress(0);
    setErrorMessage(null);
    setValidationMessages([]);

    try {
      const hintLabel =
        subjectHint === "room"
          ? "Subject type: Room / Indoor Space"
          : subjectHint === "object"
            ? "Subject type: Physical Object / Part"
            : undefined;

      setStatusMessage("Creating project workspace...");
      const created = await createNewProject({
        name: projectName.trim() || undefined,
        description: hintLabel,
      });

      setStatusMessage(`Uploading ${queue.length} file(s) in original quality...`);
      await uploadProjectFiles(
        created.project_id,
        queue.map((item) => item.file),
        (pct) => setUploadProgress(pct)
      );

      for (const item of queue) {
        if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
      }
      setQueue([]);

      if (colmapStatus?.available) {
        setStatusMessage("Starting automatic 3D reconstruction...");
        try {
          await startReconstruction(created.project_id, "colmap");
        } catch {
          // Even if reconstruction cannot auto-start (e.g. fewer than 3 images), proceed to processing view cleanly
        }
      }

      await refreshProjectData(created.project_id);
      navigate(`/projects/${created.project_id}/process`);
    } catch (err) {
      setErrorMessage(extractApiError(err).message);
    } finally {
      setSubmitting(false);
      setStatusMessage(null);
    }
  };

  const imageCount = queue.filter((q) => q.mediaType === "image").length;
  const videoCount = queue.filter((q) => q.mediaType === "video").length;

  return (
    <div className="mx-auto max-w-4xl space-y-8 py-6">
      {/* Product Hero */}
      <section className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight text-cad-text sm:text-3xl">
          CAD File Automation
        </h1>
        <p className="text-sm text-cad-muted">
          Turn photographs and videos into 3D models and CAD files.
        </p>
      </section>

      {/* Main Upload Form */}
      <form
        onSubmit={(e) => void handleUploadAndStart(e)}
        className="space-y-6 border border-cad-border bg-cad-panel p-5 sm:p-6"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="project-name-input" className="mb-1.5 block text-xs font-medium text-cad-text">
              Project Name
            </label>
            <input
              id="project-name-input"
              type="text"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              maxLength={120}
              placeholder="e.g. Aluminum Bracket or Studio Room"
              className="w-full border border-cad-border bg-cad-surface px-3 py-2 text-xs text-cad-text placeholder:text-cad-muted focus:border-cad-accent focus:outline-none"
            />
          </div>

          <div>
            <span className="mb-1.5 block text-xs font-medium text-cad-text">
              Subject Type (Optional)
            </span>
            <div className="grid grid-cols-3 border border-cad-border bg-cad-surface text-xs">
              {(
                [
                  { id: "auto", label: "Auto-detect" },
                  { id: "object", label: "Object" },
                  { id: "room", label: "Room / Space" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setSubjectHint(opt.id)}
                  className={`px-2 py-2 text-center transition-colors ${
                    subjectHint === opt.id
                      ? "bg-cad-accent font-medium text-white"
                      : "text-cad-muted hover:text-cad-text"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Prominent Drag & Drop Zone */}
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
          className={`border border-dashed px-6 py-10 text-center transition-colors ${
            dragActive
              ? "border-cad-accent bg-cad-surface"
              : "border-cad-border bg-cad-surface/40 hover:border-cad-muted"
          }`}
        >
          <Upload className="mx-auto mb-3 h-7 w-7 text-cad-accent" />
          <div className="text-sm font-medium text-cad-text">
            Drag and drop photographs or videos here
          </div>
          <p className="mt-1 text-xs text-cad-muted">
            Supports JPG, PNG, WEBP photos and MP4, MOV, AVI videos in original quality (up to 100 MB per file, 50 files per upload).
          </p>

          <div className="mt-5 flex justify-center">
            <input
              ref={fileInputRef}
              type="file"
              accept=".jpg,.jpeg,.png,.webp,.mp4,.mov,.avi,image/*,video/*"
              multiple
              className="hidden"
              onChange={(e) => {
                addFilesToQueue(e.target.files);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={submitting}
              className="border border-cad-border bg-cad-panel px-4 py-2 text-xs font-medium text-cad-text hover:bg-cad-elevated disabled:opacity-50"
            >
              Browse Files
            </button>
          </div>
        </div>

        {/* Capture Guidance */}
        <div className="flex items-start gap-2.5 border border-cad-border bg-cad-surface/40 px-3.5 py-2.5 text-xs text-cad-muted">
          <Layers className="mt-0.5 h-4 w-4 shrink-0 text-cad-accent" />
          <span>
            For best 3D accuracy, upload overlapping sharp photographs taken around all sides of the object or room under even lighting. Avoid messaging-app compression or strong reflections.
          </span>
        </div>

        {/* Validation Feedback */}
        {validationMessages.length > 0 && (
          <div className="border border-amber-800/80 bg-amber-950/25 p-3 text-xs text-amber-200">
            <div className="font-medium">Some files were skipped:</div>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">
              {validationMessages.map((msg, i) => (
                <li key={i}>{msg}</li>
              ))}
            </ul>
          </div>
        )}

        {/* Selected Media Preview Grid */}
        {queue.length > 0 && (
          <div className="space-y-3 border-t border-cad-border pt-4">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-cad-text">
                Selected Files ({queue.length}) — {imageCount} photo(s), {videoCount} video(s)
              </span>
              {!submitting && (
                <button
                  type="button"
                  onClick={() => {
                    for (const item of queue) {
                      if (item.previewUrl) URL.revokeObjectURL(item.previewUrl);
                    }
                    setQueue([]);
                  }}
                  className="text-cad-muted hover:text-cad-text"
                >
                  Clear all
                </button>
              )}
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
              {queue.map((item) => (
                <div
                  key={item.localId}
                  className="group relative border border-cad-border bg-cad-surface p-2"
                >
                  <div className="mb-1.5 flex h-24 items-center justify-center overflow-hidden bg-cad-bg">
                    {item.previewUrl ? (
                      <img
                        src={item.previewUrl}
                        alt={item.file.name}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <FileVideo className="h-7 w-7 text-cad-muted" />
                    )}
                  </div>
                  <div className="flex items-center justify-between gap-1 text-[11px]">
                    <span className="truncate text-cad-text" title={item.file.name}>
                      {item.file.name}
                    </span>
                    <span className="shrink-0 text-cad-muted">
                      {item.mediaType === "image" ? (
                        <ImageIcon className="inline h-3 w-3" />
                      ) : (
                        <FileVideo className="inline h-3 w-3" />
                      )}
                    </span>
                  </div>
                  <div className="mt-0.5 text-[10px] text-cad-muted">
                    {formatBytes(item.file.size)}
                  </div>

                  {!submitting && (
                    <button
                      type="button"
                      onClick={() => removeFromQueue(item.localId)}
                      title="Remove file"
                      className="absolute right-1.5 top-1.5 bg-black/75 p-1 text-cad-muted hover:text-white"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Upload Progress */}
        {submitting && (
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs text-cad-muted">
              <span>{statusMessage ?? "Uploading..."}</span>
              <span className="font-mono">{uploadProgress}%</span>
            </div>
            <div className="h-1.5 w-full bg-cad-surface">
              <div
                className="h-full bg-cad-accent transition-all"
                style={{ width: `${uploadProgress}%` }}
              />
            </div>
          </div>
        )}

        {errorMessage && (
          <div className="flex items-start gap-2 border border-red-800/80 bg-red-950/30 p-3 text-xs text-red-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
            <span>{errorMessage}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <div className="text-xs text-cad-muted">
            {!backendConnected
              ? "Waiting for backend connection..."
              : colmapStatus?.available
                ? "Automatic reconstruction pipeline ready."
                : "Files will be uploaded safely; start processing when the engine is ready."}
          </div>

          <button
            type="submit"
            disabled={submitting || queue.length === 0 || !backendConnected}
            className="flex items-center gap-2 bg-cad-accent px-5 py-2.5 text-xs font-semibold text-white hover:bg-cad-accentHover disabled:opacity-40"
          >
            <span>{submitting ? "Uploading..." : "Upload & Start Processing"}</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </form>

      {/* Recent Projects Quick Access */}
      {projects.length > 0 && (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold tracking-wider text-cad-muted uppercase">
              Recent Projects
            </h2>
            <Link to="/projects" className="text-xs text-cad-accent hover:underline">
              View all projects ({projects.length})
            </Link>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {projects.slice(0, 3).map((proj) => (
              <button
                key={proj.project_id}
                type="button"
                onClick={() => {
                  void selectProject(proj.project_id).then(() =>
                    navigate(`/projects/${proj.project_id}/results`)
                  );
                }}
                className="border border-cad-border bg-cad-panel p-3.5 text-left transition-colors hover:border-cad-muted hover:bg-cad-surface"
              >
                <div className="truncate text-xs font-semibold text-cad-text">{proj.name}</div>
                <div className="mt-1 text-[11px] text-cad-muted">
                  {proj.image_count} photo(s) · {proj.video_count} video(s)
                </div>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
