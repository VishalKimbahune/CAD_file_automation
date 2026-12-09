"""Image normalization/resizing and OpenCV video frame extraction for COLMAP."""

from dataclasses import dataclass
import logging
import math
from pathlib import Path

import cv2
from cv2.typing import MatLike
import numpy as np

from ..core.config import Settings
from .storage_service import ColmapJobPaths, ProjectPaths, ensure_within_base, read_json_file

logger = logging.getLogger(__name__)

_DUPLICATE_FRAME_MAD_THRESHOLD = 2.0


@dataclass(frozen=True)
class PreparedMediaSummary:
    """Counts of prepared images and extracted video frames."""

    input_image_count: int
    prepared_image_count: int
    extracted_video_frame_count: int
    skipped_image_count: int
    skipped_video_count: int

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
    """Compute a compact grayscale thumbnail for near-duplicate frame detection."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)


def _is_near_duplicate(prev_thumb: MatLike | None, curr_thumb: MatLike) -> bool:
    """Return True when two consecutive frames differ by less than the MAD threshold."""
    if prev_thumb is None:
        return False
    curr_f32 = np.asarray(curr_thumb, dtype=np.float32)
    prev_f32 = np.asarray(prev_thumb, dtype=np.float32)
    mad = float(np.mean(np.abs(curr_f32 - prev_f32)))
    return mad < _DUPLICATE_FRAME_MAD_THRESHOLD


def _prepare_single_image(
    src_path: Path,
    dest_path: Path,
    max_image_size: int,
) -> bool:
    """Read, normalize orientation/channels, resize, and write a prepared JPEG image."""
    if not src_path.is_file():
        logger.warning("Uploaded image file missing: %s", src_path.name)
        return False

    image = cv2.imread(str(src_path), cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        logger.warning("Skipping unreadable or corrupted image: %s", src_path.name)
        return False

    resized = _resize_preserve_aspect(image, max_image_size)
    written = cv2.imwrite(str(dest_path), resized, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not written:
        logger.warning("Failed writing prepared image: %s", dest_path.name)
        return False
    return True


def _extract_video_frames(
    video_path: Path,
    output_dir: Path,
    video_index: int,
    settings: Settings,
) -> tuple[int, bool]:
    """Extract non-duplicate keyframes from a video at a configurable time interval."""
    if not video_path.is_file():
        logger.warning("Uploaded video file missing: %s", video_path.name)
        return 0, False

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        logger.warning("Skipping corrupted or unsupported video: %s", video_path.name)
        return 0, False

    extracted_count = 0
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        if not math.isfinite(fps) or fps <= 0.0:
            fps = 30.0

        frame_step = max(1, int(round(fps * settings.colmap_video_frame_interval)))
        frame_idx = 0
        prev_thumb: MatLike | None = None

        while extracted_count < settings.colmap_max_video_frames:
            grabbed = capture.grab()
            if not grabbed:
                break

            if frame_idx % frame_step == 0:
                retrieved, frame = capture.retrieve()
                if retrieved and frame is not None and frame.size > 0:
                    curr_thumb = _compute_thumbnail(frame)
                    if not _is_near_duplicate(prev_thumb, curr_thumb):
                        resized = _resize_preserve_aspect(frame, settings.colmap_max_image_size)
                        dest_name = f"vid_{video_index:02d}_frame_{extracted_count + 1:04d}.jpg"
                        dest_path = ensure_within_base(output_dir / dest_name, output_dir)
                        if cv2.imwrite(str(dest_path), resized, [cv2.IMWRITE_JPEG_QUALITY, 95]):
                            extracted_count += 1
                            prev_thumb = curr_thumb
            frame_idx += 1
    finally:
        capture.release()

    return extracted_count, True


def prepare_project_media(
    settings: Settings,
    project_paths: ProjectPaths,
    job_paths: ColmapJobPaths,
) -> PreparedMediaSummary:
    """Prepare uploaded project images and extract video frames into the job workspace."""
    uploads = read_json_file(project_paths.uploads_meta_file, [])
    if not isinstance(uploads, list):
        uploads = []

    image_records = [item for item in uploads if item.get("media_type") == "image"]
    video_records = [item for item in uploads if item.get("media_type") == "video"]

    prepared_image_count = 0
    skipped_image_count = 0
    for idx, record in enumerate(image_records, start=1):
        stored_name = Path(str(record.get("stored_filename", ""))).name
        if not stored_name:
            skipped_image_count += 1
            continue
        src_path = ensure_within_base(project_paths.images / stored_name, project_paths.images)
        dest_path = ensure_within_base(job_paths.images / f"img_{idx:04d}.jpg", job_paths.images)
        if _prepare_single_image(src_path, dest_path, settings.colmap_max_image_size):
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
        frames_saved, opened_ok = _extract_video_frames(
            video_path=src_path,
            output_dir=job_paths.images,
            video_index=vid_idx,
            settings=settings,
        )
        if not opened_ok:
            skipped_video_count += 1
        extracted_video_frame_count += frames_saved

    summary = PreparedMediaSummary(
        input_image_count=len(image_records),
        prepared_image_count=prepared_image_count,
        extracted_video_frame_count=extracted_video_frame_count,
        skipped_image_count=skipped_image_count,
        skipped_video_count=skipped_video_count,
    )

    if summary.total_usable_images < settings.colmap_min_images:
        raise RuntimeError(
            f"Insufficient usable images for COLMAP reconstruction "
            f"({summary.total_usable_images} prepared; minimum required is {settings.colmap_min_images})."
        )

    return summary
