"""Image normalization, blur/viewpoint-aware video frame extraction, and media diagnostics."""

from dataclasses import dataclass
import logging
import math
from pathlib import Path

import cv2
from cv2.typing import MatLike
import numpy as np

from ..core.config import Settings
from .storage_service import (
    ColmapJobPaths,
    ProjectPaths,
    atomic_write_json,
    ensure_within_base,
    read_json_file,
)

logger = logging.getLogger(__name__)

_DUPLICATE_FRAME_MAD_THRESHOLD = 1.5
_MIN_SHARPNESS_THRESHOLD = 15.0
_THUMBNAIL_MAX_EDGE = 160


@dataclass(frozen=True)
class PreparedMediaSummary:
    """Counts and diagnostics for prepared images and extracted video frames."""

    input_image_count: int
    prepared_image_count: int
    extracted_video_frame_count: int
    skipped_image_count: int
    skipped_video_count: int
    single_camera_eligible: bool = False
    dominant_width: int = 0
    dominant_height: int = 0

    @property
    def total_usable_images(self) -> int:
        return self.prepared_image_count + self.extracted_video_frame_count


def _resize_preserve_aspect(frame: MatLike, max_dimension: int) -> MatLike:
    """Resize an image/frame so its longest edge does not exceed max_dimension."""
    height, width = frame.shape[:2]
    longest_edge = max(height, width)
    if longest_edge <= max_dimension:
        return frame

    scale = max_dimension / float(longest_edge)
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    return cv2.resize(frame, (new_width, new_height), interpolation=cv2.INTER_AREA)


def _compute_thumbnail(frame: MatLike) -> MatLike:
    """Compute a compact 64x64 grayscale thumbnail for frame difference comparison."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)


def _compute_sharpness(frame: MatLike) -> float:
    """Estimate image focus/sharpness using Laplacian variance."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _thumbnail_mad(prev_thumb: MatLike | None, curr_thumb: MatLike) -> float:
    """Return mean absolute difference between two normalized 64x64 thumbnails."""
    if prev_thumb is None:
        return 255.0
    curr_f32 = np.asarray(curr_thumb, dtype=np.float32)
    prev_f32 = np.asarray(prev_thumb, dtype=np.float32)
    return float(np.mean(np.abs(curr_f32 - prev_f32)))


def _save_preview_thumbnail(frame: MatLike, thumb_path: Path) -> None:
    """Write a lightweight 160px preview thumbnail without altering prepared frames."""
    thumb = _resize_preserve_aspect(frame, _THUMBNAIL_MAX_EDGE)
    cv2.imwrite(str(thumb_path), thumb, [cv2.IMWRITE_JPEG_QUALITY, 82])


def _prepare_single_image(
    src_path: Path,
    dest_path: Path,
    thumb_path: Path,
    max_image_size: int,
) -> dict | None:
    """Read, normalize orientation/channels, resize, and write a prepared JPEG + thumbnail."""
    if not src_path.is_file():
        logger.warning("Uploaded image file missing: %s", src_path.name)
        return None

    image = cv2.imread(str(src_path), cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        logger.warning("Skipping unreadable or corrupted image: %s", src_path.name)
        return None

    orig_h, orig_w = image.shape[:2]
    blur_score = round(_compute_sharpness(image), 2)
    resized = _resize_preserve_aspect(image, max_image_size)
    written = cv2.imwrite(str(dest_path), resized, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not written:
        logger.warning("Failed writing prepared image: %s", dest_path.name)
        return None

    _save_preview_thumbnail(resized, thumb_path)
    out_h, out_w = resized.shape[:2]
    return {
        "filename": dest_path.name,
        "thumbnail": thumb_path.name,
        "kind": "prepared_photo",
        "width": int(out_w),
        "height": int(out_h),
        "original_width": int(orig_w),
        "original_height": int(orig_h),
        "orientation": "portrait" if out_h > out_w else "landscape",
        "blur_score": blur_score,
        "timestamp_ms": None,
        "source_frame_index": None,
    }


def _extract_video_frames(
    video_path: Path,
    output_dir: Path,
    thumbnails_dir: Path,
    video_index: int,
    source_filename: str,
    settings: Settings,
) -> tuple[list[dict], dict]:
    """Decode video and select sharpest, non-duplicate keyframes across temporal windows."""
    diag: dict = {
        "source_filename": source_filename,
        "decoded_ok": False,
        "codec": None,
        "width": 0,
        "height": 0,
        "orientation": None,
        "fps_header": 0.0,
        "duration_seconds": 0.0,
        "decoded_frames": 0,
        "is_variable_frame_rate": False,
        "extracted_count": 0,
        "rejected_blur_count": 0,
        "rejected_duplicate_count": 0,
        "error": None,
    }

    if not video_path.is_file():
        diag["error"] = "Uploaded video file is missing on disk."
        logger.warning("Uploaded video file missing: %s", video_path.name)
        return [], diag

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        diag["error"] = "OpenCV failed to open video container or unsupported codec."
        logger.warning("Skipping corrupted or unsupported video: %s", video_path.name)
        return [], diag

    max_frames = max(1, int(settings.colmap_max_video_frames))
    try:
        fps_header = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        if not math.isfinite(fps_header) or fps_header <= 0.0:
            fps_header = 30.0
        header_frames = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fourcc_int = int(capture.get(cv2.CAP_PROP_FOURCC) or 0)
        codec = "".join(chr((fourcc_int >> (8 * i)) & 0xFF) for i in range(4)).strip("\x00")
        diag["codec"] = codec or "unknown"
        diag["fps_header"] = round(fps_header, 3)

        # Estimate target keyframe count based on video duration while staying <= max_frames.
        est_duration = (header_frames / fps_header) if header_frames > 0 else 0.0
        if est_duration > 0.0:
            interval_target = int(math.ceil(est_duration / max(0.2, settings.colmap_video_frame_interval)))
            target_frames = max(min(max_frames, max(3, interval_target)), min(max_frames, 12))
            if header_frames > max_frames * 2 and est_duration >= 5.0:
                target_frames = max_frames
        else:
            target_frames = max_frames

        if header_frames > 0:
            win_size = max(1, header_frames // max(1, target_frames))
        else:
            win_size = max(1, int(round(fps_header * settings.colmap_video_frame_interval)))

        timestamps: list[float] = []
        decoded_count = 0
        width = 0
        height = 0
        all_laps: list[float] = []
        frame_items: list[dict] = []

        # Store best frame in current temporal window: (lap, frame, idx, ts_ms, thumb)
        best_candidate: tuple[float, MatLike, int, float, MatLike] | None = None
        fallback_candidates: list[tuple[float, MatLike, int, float, MatLike]] = []
        prev_saved_thumb: MatLike | None = None
        rejected_blur = 0
        rejected_dup = 0

        def _commit_candidate(cand: tuple[float, MatLike, int, float, MatLike], enforce_blur: bool) -> bool:
            nonlocal prev_saved_thumb, rejected_blur, rejected_dup
            if len(frame_items) >= max_frames:
                return False
            lap, frame_img, f_idx, ts_ms, thumb64 = cand
            mad = _thumbnail_mad(prev_saved_thumb, thumb64)
            if prev_saved_thumb is not None and mad < _DUPLICATE_FRAME_MAD_THRESHOLD:
                rejected_dup += 1
                return False
            if enforce_blur and lap < _MIN_SHARPNESS_THRESHOLD and len(all_laps) > 20:
                rejected_blur += 1
                return False

            resized = _resize_preserve_aspect(frame_img, settings.colmap_max_image_size)
            out_idx = len(frame_items) + 1
            dest_name = f"vid_{video_index:02d}_frame_{out_idx:04d}.jpg"
            dest_path = ensure_within_base(output_dir / dest_name, output_dir)
            thumb_name = f"thumb_{dest_name}"
            thumb_path = ensure_within_base(thumbnails_dir / thumb_name, thumbnails_dir)
            if not cv2.imwrite(str(dest_path), resized, [cv2.IMWRITE_JPEG_QUALITY, 95]):
                return False
            _save_preview_thumbnail(resized, thumb_path)
            prev_saved_thumb = thumb64
            oh, ow = resized.shape[:2]
            frame_items.append(
                {
                    "filename": dest_name,
                    "thumbnail": thumb_name,
                    "kind": "video_frame",
                    "width": int(ow),
                    "height": int(oh),
                    "orientation": "portrait" if oh > ow else "landscape",
                    "blur_score": round(lap, 2),
                    "mad_from_prev": round(mad, 2),
                    "timestamp_ms": round(ts_ms, 1),
                    "source_frame_index": int(f_idx),
                    "source_filename": source_filename,
                }
            )
            return True

        while True:
            ret, frame = capture.read()
            if not ret or frame is None or frame.size == 0:
                break

            if width == 0:
                height, width = frame.shape[:2]
            ts_ms = float(capture.get(cv2.CAP_PROP_POS_MSEC) or 0.0)
            timestamps.append(ts_ms)
            lap = _compute_sharpness(frame)
            all_laps.append(lap)
            thumb64 = _compute_thumbnail(frame)

            if best_candidate is None or lap > best_candidate[0]:
                best_candidate = (lap, frame, decoded_count, ts_ms, thumb64)

            if (decoded_count + 1) % win_size == 0 and best_candidate is not None:
                fallback_candidates.append(best_candidate)
                _commit_candidate(best_candidate, enforce_blur=True)
                best_candidate = None

            decoded_count += 1

        if best_candidate is not None and len(frame_items) < max_frames:
            fallback_candidates.append(best_candidate)
            _commit_candidate(best_candidate, enforce_blur=True)

        # Fallback for low-contrast synthetic videos where every frame had low Laplacian variance
        if len(frame_items) == 0 and fallback_candidates:
            for cand in fallback_candidates:
                if len(frame_items) >= max_frames:
                    break
                _commit_candidate(cand, enforce_blur=False)

        dts = np.diff(timestamps) if len(timestamps) > 2 else np.array([], dtype=np.float64)
        is_vfr = bool(len(dts) > 0 and float(np.std(dts)) > 1.5)
        duration_s = round((timestamps[-1] / 1000.0) if timestamps and timestamps[-1] > 0 else (decoded_count / fps_header), 2)

        diag.update(
            {
                "decoded_ok": decoded_count > 0,
                "width": int(width),
                "height": int(height),
                "orientation": "portrait" if height > width else "landscape",
                "duration_seconds": duration_s,
                "decoded_frames": decoded_count,
                "is_variable_frame_rate": is_vfr,
                "extracted_count": len(frame_items),
                "rejected_blur_count": rejected_blur,
                "rejected_duplicate_count": rejected_dup,
                "error": None if decoded_count > 0 else "Video decoded zero valid frames.",
            }
        )
    finally:
        capture.release()

    return frame_items, diag


def prepare_project_media(
    settings: Settings,
    project_paths: ProjectPaths,
    job_paths: ColmapJobPaths,
) -> PreparedMediaSummary:
    """Prepare uploaded project images/videos and persist diagnostics & thumbnails."""
    uploads = read_json_file(project_paths.uploads_meta_file, [])
    if not isinstance(uploads, list):
        uploads = []

    image_records = [item for item in uploads if item.get("media_type") == "image"]
    video_records = [item for item in uploads if item.get("media_type") == "video"]

    thumbnails_dir = ensure_within_base(job_paths.workspace / "thumbnails", job_paths.workspace)
    thumbnails_dir.mkdir(parents=True, exist_ok=True)

    prepared_items: list[dict] = []
    video_diagnostics: list[dict] = []

    prepared_image_count = 0
    skipped_image_count = 0
    for idx, record in enumerate(image_records, start=1):
        stored_name = Path(str(record.get("stored_filename", ""))).name
        if not stored_name:
            skipped_image_count += 1
            continue
        src_path = ensure_within_base(project_paths.images / stored_name, project_paths.images)
        dest_name = f"img_{idx:04d}.jpg"
        dest_path = ensure_within_base(job_paths.images / dest_name, job_paths.images)
        thumb_path = ensure_within_base(thumbnails_dir / f"thumb_{dest_name}", thumbnails_dir)
        meta = _prepare_single_image(src_path, dest_path, thumb_path, settings.colmap_max_image_size)
        if meta is not None:
            meta["source_filename"] = record.get("original_filename", stored_name)
            prepared_items.append(meta)
            prepared_image_count += 1
        else:
            skipped_image_count += 1

    extracted_video_frame_count = 0
    skipped_video_count = 0
    for vid_idx, record in enumerate(video_records, start=1):
        stored_name = Path(str(record.get("stored_filename", ""))).name
        if not stored_name:
            skipped_video_count += 1
            continue
        src_path = ensure_within_base(project_paths.videos / stored_name, project_paths.videos)
        frames_meta, vid_diag = _extract_video_frames(
            video_path=src_path,
            output_dir=job_paths.images,
            thumbnails_dir=thumbnails_dir,
            video_index=vid_idx,
            source_filename=str(record.get("original_filename", stored_name)),
            settings=settings,
        )
        video_diagnostics.append(vid_diag)
        if not vid_diag["decoded_ok"]:
            skipped_video_count += 1
        prepared_items.extend(frames_meta)
        extracted_video_frame_count += len(frames_meta)

    dims = {(item["width"], item["height"]) for item in prepared_items if item["width"] > 0}
    single_camera_eligible = len(dims) == 1 and len(video_records) <= 1
    dom_w, dom_h = next(iter(dims)) if len(dims) == 1 else (0, 0)

    prepared_report = {
        "input_image_count": len(image_records),
        "prepared_image_count": prepared_image_count,
        "input_video_count": len(video_records),
        "extracted_video_frame_count": extracted_video_frame_count,
        "skipped_image_count": skipped_image_count,
        "skipped_video_count": skipped_video_count,
        "single_camera_eligible": single_camera_eligible,
        "dominant_width": dom_w,
        "dominant_height": dom_h,
        "video_diagnostics": video_diagnostics,
        "images": prepared_items,
    }
    prep_meta_path = ensure_within_base(job_paths.workspace / "prepared_media.json", job_paths.workspace)
    atomic_write_json(prep_meta_path, prepared_report)

    summary = PreparedMediaSummary(
        input_image_count=len(image_records),
        prepared_image_count=prepared_image_count,
        extracted_video_frame_count=extracted_video_frame_count,
        skipped_image_count=skipped_image_count,
        skipped_video_count=skipped_video_count,
        single_camera_eligible=single_camera_eligible,
        dominant_width=dom_w,
        dominant_height=dom_h,
    )

    if summary.total_usable_images < settings.colmap_min_images:
        vid_errs = "; ".join(d["error"] for d in video_diagnostics if d.get("error"))
        extra = f" Video decode detail: {vid_errs}" if vid_errs else ""
        raise RuntimeError(
            f"Insufficient usable images for COLMAP reconstruction "
            f"({summary.total_usable_images} prepared; minimum required is {settings.colmap_min_images}).{extra}"
        )

    return summary
