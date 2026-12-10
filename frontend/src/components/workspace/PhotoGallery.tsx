import { CheckCircle2, Download, Image as ImageIcon, Maximize2, Trash2, X } from "lucide-react";
import { useState } from "react";
import { getUploadFileUrl } from "../../api/uploads";
import type { UploadMetadataResponse } from "../../api/types";
import { useWorkbench } from "../../context/WorkbenchContext";
import { formatBytes, formatTimestamp, shortUuid } from "../../utils/format";

export function PhotoGallery({ allowDelete = true }: { allowDelete?: boolean }) {
  const {
    selectedProject,
    uploads,
    selectedUpload,
    setSelectedUpload,
    removeUploadedFile,
    reconstructions,
    reconstructionInputsMap,
  } = useWorkbench();

  const [inspectedFile, setInspectedFile] = useState<UploadMetadataResponse | null>(null);
  const [imageDims, setImageDims] = useState<{ width: number; height: number } | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  if (!selectedProject) {
    return (
      <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
        Select or create a project to view uploaded photographs.
      </div>
    );
  }

  const imageFiles = uploads.filter((u) => u.media_type === "image");
  const latestCompletedRecon = reconstructions.find((r) => r.status === "completed") ?? null;
  const latestReconInputs = latestCompletedRecon
    ? reconstructionInputsMap[latestCompletedRecon.job_id]
    : undefined;

  const getReconMembershipLabel = (fileId: string): { label: string; highlight: boolean } => {
    if (!latestCompletedRecon) {
      return { label: "Not reconstructed yet", highlight: false };
    }
    if (!latestReconInputs) {
      return { label: `Job ${shortUuid(latestCompletedRecon.job_id)}`, highlight: false };
    }
    if (latestReconInputs.registered_file_ids.includes(fileId)) {
      return { label: "Registered in SfM", highlight: true };
    }
    if (latestReconInputs.input_file_ids.includes(fileId)) {
      return { label: "Included in SfM", highlight: false };
    }
    return { label: "Uploaded after SfM", highlight: false };
  };

  const handleDelete = async (fileId: string) => {
    setDeletingId(fileId);
    try {
      await removeUploadedFile(fileId);
      if (inspectedFile?.file_id === fileId) {
        setInspectedFile(null);
      }
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border border-cad-border bg-cad-panel px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <ImageIcon className="h-3.5 w-3.5 text-cad-accent" />
          <span className="font-semibold uppercase">
            Photograph Gallery ({imageFiles.length})
          </span>
        </div>
        {latestCompletedRecon && (
          <span className="font-mono text-[11px] text-cad-muted">
            Latest SfM: {shortUuid(latestCompletedRecon.job_id)} (
            {latestCompletedRecon.prepared_image_count} prepared inputs)
          </span>
        )}
      </div>

      {imageFiles.length === 0 ? (
        <div className="border border-cad-border bg-cad-panel p-6 text-center text-xs text-cad-muted">
          No photographs uploaded in this project yet. Original photos remain unaltered on disk when
          uploaded.
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
          {imageFiles.map((file) => {
            const thumbUrl = getUploadFileUrl(selectedProject.project_id, file.file_id);
            const membership = getReconMembershipLabel(file.file_id);
            const isSelected = selectedUpload?.file_id === file.file_id;
            return (
              <div
                key={file.file_id}
                onClick={() => setSelectedUpload(file)}
                className={`group flex flex-col border bg-cad-panel transition-colors ${
                  isSelected ? "border-cad-accent" : "border-cad-border hover:border-cad-muted"
                }`}
              >
                <div className="relative aspect-[4/3] w-full overflow-hidden bg-[#0b0d11]">
                  <img
                    src={thumbUrl}
                    alt={file.original_filename}
                    loading="lazy"
                    className="h-full w-full object-contain"
                  />
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setImageDims(null);
                      setInspectedFile(file);
                      setSelectedUpload(file);
                    }}
                    title="Inspect original photograph"
                    className="absolute right-1.5 top-1.5 border border-cad-border bg-cad-panel/90 p-1 text-cad-text opacity-85 hover:bg-cad-elevated hover:opacity-100"
                  >
                    <Maximize2 className="h-3 w-3" />
                  </button>
                </div>

                <div className="space-y-1 p-2 text-[11px]">
                  <div
                    className="truncate font-medium text-cad-text"
                    title={file.original_filename}
                  >
                    {file.original_filename}
                  </div>
                  <div className="flex items-center justify-between font-mono text-[10px] text-cad-muted">
                    <span>{formatBytes(file.file_size)}</span>
                    <span>{file.content_type.replace("image/", "")}</span>
                  </div>
                  <div className="flex items-center justify-between pt-0.5">
                    <span
                      className={`inline-flex items-center gap-1 font-mono text-[10px] ${
                        membership.highlight ? "text-emerald-400" : "text-cad-muted"
                      }`}
                    >
                      {membership.highlight && <CheckCircle2 className="h-3 w-3" />}
                      <span>{membership.label}</span>
                    </span>
                    {allowDelete && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleDelete(file.file_id);
                        }}
                        disabled={deletingId === file.file_id}
                        title="Delete uploaded photograph"
                        className="text-cad-muted hover:text-red-400 disabled:opacity-40"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Individual Image Inspection Modal */}
      {inspectedFile && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4">
          <div className="flex max-h-[90vh] w-full max-w-4xl flex-col border border-cad-border bg-cad-panel">
            <div className="flex items-center justify-between border-b border-cad-border px-4 py-2 text-xs">
              <div className="flex items-center gap-2">
                <ImageIcon className="h-3.5 w-3.5 text-cad-accent" />
                <span className="font-medium text-cad-text">{inspectedFile.original_filename}</span>
                {imageDims && (
                  <span className="font-mono text-[11px] text-cad-muted">
                    ({imageDims.width} × {imageDims.height} px)
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                <a
                  href={getUploadFileUrl(selectedProject.project_id, inspectedFile.file_id, true)}
                  className="flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-1 text-[11px] text-cad-text hover:bg-cad-elevated"
                >
                  <Download className="h-3 w-3" />
                  <span>Original File</span>
                </a>
                <button
                  type="button"
                  onClick={() => setInspectedFile(null)}
                  className="border border-cad-border bg-cad-surface p-1 text-cad-muted hover:text-cad-text"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto bg-[#0b0d11] p-4">
              <img
                src={getUploadFileUrl(selectedProject.project_id, inspectedFile.file_id)}
                alt={inspectedFile.original_filename}
                onLoad={(e) => {
                  setImageDims({
                    width: e.currentTarget.naturalWidth,
                    height: e.currentTarget.naturalHeight,
                  });
                }}
                className="max-h-[68vh] max-w-full object-contain"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-cad-border bg-cad-surface px-4 py-2 font-mono text-[11px] text-cad-muted">
              <span>
                File ID: {inspectedFile.file_id} | Size: {formatBytes(inspectedFile.file_size)}
              </span>
              <span>
                Type: {inspectedFile.content_type} | Uploaded:{" "}
                {formatTimestamp(inspectedFile.uploaded_at)}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
