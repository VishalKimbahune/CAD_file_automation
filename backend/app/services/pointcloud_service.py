"""Open3D point-cloud validation, processing pipeline, and persistent job management."""

from datetime import datetime, timezone
import logging
import math
import os
from pathlib import Path
import tempfile
import threading
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
import numpy as np
import open3d as o3d

from ..core.config import Settings
from ..schemas.pointcloud import (
    BoundingBoxStats,
    PointCloudFormat,
    PointCloudJobListResponse,
    PointCloudJobResponse,
    PointCloudOutputMetadataResponse,
    PointCloudProcessingOptions,
    PointCloudStats,
)
from .project_service import require_existing_project
from .storage_service import (
    PointCloudJobPaths,
    atomic_write_json,
    ensure_pointcloud_job_directories,
    ensure_within_base,
    get_pointcloud_job_paths,
    read_json_file,
)
from .upload_service import sanitize_original_filename

logger = logging.getLogger(__name__)

SUPPORTED_POINTCLOUD_EXTENSIONS: dict[str, PointCloudFormat] = {
    ".ply": "ply",
    ".pcd": "pcd",
    ".xyz": "xyz",
}

ACTIVE_POINTCLOUD_STATUSES = frozenset({"queued", "processing"})

_LOCK_GUARD = threading.Lock()
_POINTCLOUD_LOCKS: dict[str, threading.Lock] = {}


class PointCloudProcessingError(RuntimeError):
    """Raised when point-cloud loading, validation, or Open3D processing fails."""


def _get_project_lock(project_id: UUID) -> threading.Lock:
    key = str(project_id)
    with _LOCK_GUARD:
        lock = _POINTCLOUD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _POINTCLOUD_LOCKS[key] = lock
        return lock


def _validate_pointcloud_header(header: bytes, fmt: PointCloudFormat) -> None:
    """Validate initial file bytes to reject empty or obviously malformed uploads."""
    if len(header) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded point-cloud file is empty.",
        )

    if fmt == "ply":
        if not header.lstrip().lower().startswith(b"ply"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid PLY file: missing 'ply' header signature.",
            )
    elif fmt == "pcd":
        upper = header[:1024].upper()
        if b"POINTS" not in upper and b"FIELDS" not in upper and b"VERSION" not in upper:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid PCD file: missing PCD header metadata.",
            )
    elif fmt == "xyz":
        try:
            text = header[:2048].decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid XYZ file: expected UTF-8/ASCII numeric coordinates.",
            ) from exc

        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            parts = stripped.split()
            if len(parts) < 3:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid XYZ file: each point line must contain at least X Y Z.",
                )
            try:
                coords = [float(parts[0]), float(parts[1]), float(parts[2])]
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid XYZ file: coordinates must be numeric.",
                ) from exc
            if not all(math.isfinite(val) for val in coords):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid XYZ file: coordinates must be finite numbers.",
                )
            return

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid XYZ file: no coordinate rows found.",
        )


async def _stream_pointcloud_upload(
    upload_file: UploadFile,
    dest_dir: Path,
    ext: str,
    fmt: PointCloudFormat,
    max_file_size: int,
    chunk_size: int,
) -> tuple[Path, int]:
    """Stream an uploaded point-cloud file to disk while enforcing size and header checks."""
    temp_path: Path | None = None
    total_bytes = 0
    header_checked = False
    header_buffer = bytearray()

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=dest_dir,
            prefix=".pcd_upload_",
            suffix=".part",
            delete=False,
        ) as temp_handle:
            temp_path = Path(temp_handle.name)

            while True:
                chunk = await upload_file.read(chunk_size)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > max_file_size:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=(
                            f"Point-cloud file exceeds maximum allowed size of "
                            f"{max_file_size} bytes."
                        ),
                    )

                if not header_checked:
                    header_buffer.extend(chunk[: max(2048 - len(header_buffer), 0)])
                    if len(header_buffer) >= 64:
                        _validate_pointcloud_header(bytes(header_buffer), fmt)
                        header_checked = True

                temp_handle.write(chunk)

        if not header_checked:
            _validate_pointcloud_header(bytes(header_buffer), fmt)

        final_path = ensure_within_base(dest_dir / f"input{ext}", dest_dir)
        if final_path.exists():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Input point-cloud file already exists for this job.",
            )
        os.replace(temp_path, final_path)
        return final_path, total_bytes
    except Exception:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise
    finally:
        await upload_file.close()


def compute_point_cloud_stats(pcd: o3d.geometry.PointCloud) -> PointCloudStats:
    """Compute point count, attribute presence, and axis-aligned bounding box stats."""
    point_count = len(pcd.points)
    if point_count == 0:
        raise PointCloudProcessingError("Cannot compute statistics for an empty point cloud.")

    aabb = pcd.get_axis_aligned_bounding_box()
    return PointCloudStats(
        point_count=point_count,
        has_normals=bool(pcd.has_normals() and len(pcd.normals) == point_count),
        has_colors=bool(pcd.has_colors() and len(pcd.colors) == point_count),
        bounding_box=BoundingBoxStats(
            min_bound=[float(v) for v in aabb.get_min_bound()],
            max_bound=[float(v) for v in aabb.get_max_bound()],
            extent=[float(v) for v in aabb.get_extent()],
            center=[float(v) for v in aabb.get_center()],
        ),
    )


def _write_ply_atomically(pcd: o3d.geometry.PointCloud, target_path: Path) -> int:
    """Write a processed PLY file via a temporary file and atomic replacement."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=target_path.parent,
            prefix=".processed_",
            suffix=".ply",
            delete=False,
        ) as tmp_handle:
            tmp_path = Path(tmp_handle.name)

        written = o3d.io.write_point_cloud(str(tmp_path), pcd)
        if not written or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            raise PointCloudProcessingError("Failed writing processed PLY point cloud.")

        os.replace(tmp_path, target_path)
        return int(target_path.stat().st_size)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def process_point_cloud_file(
    input_path: Path,
    input_format: PointCloudFormat,
    output_ply_path: Path,
    options: PointCloudProcessingOptions,
) -> dict:
    """Load, validate, filter, estimate/orient normals, and save a point cloud using Open3D."""
    try:
        pcd = o3d.io.read_point_cloud(str(input_path), format=input_format)
    except Exception as exc:
        raise PointCloudProcessingError(f"Open3D failed to read '{input_format}' file.") from exc

    if pcd is None or pcd.is_empty():
        raise PointCloudProcessingError("Point cloud contains zero valid points.")

    pcd = pcd.remove_non_finite_points(remove_nan=True, remove_infinite=True)
    if pcd.is_empty():
        raise PointCloudProcessingError("Point cloud contains no finite 3D coordinates.")

    input_stats = compute_point_cloud_stats(pcd)
    downsampled_points_removed = 0
    removed_outliers_count = 0

    if options.voxel_size is not None:
        before_count = len(pcd.points)
        pcd = pcd.voxel_down_sample(voxel_size=options.voxel_size)
        downsampled_points_removed = max(0, before_count - len(pcd.points))
        if pcd.is_empty():
            raise PointCloudProcessingError("All points were removed during voxel downsampling.")

    if options.enable_statistical_outlier_removal:
        before_count = len(pcd.points)
        if before_count >= 2:
            pcd, _ = pcd.remove_statistical_outlier(
                nb_neighbors=options.stat_nb_neighbors,
                std_ratio=options.stat_std_ratio,
            )
        removed_outliers_count += max(0, before_count - len(pcd.points))
        if pcd.is_empty():
            raise PointCloudProcessingError(
                "All points were removed by statistical outlier removal."
            )

    if options.enable_radius_outlier_removal:
        before_count = len(pcd.points)
        pcd, _ = pcd.remove_radius_outlier(
            nb_points=options.radius_nb_points,
            radius=options.radius,
        )
        removed_outliers_count += max(0, before_count - len(pcd.points))
        if pcd.is_empty():
            raise PointCloudProcessingError(
                "All points were removed by radius outlier removal."
            )

    normals_estimated = False
    normals_oriented = False
    if options.estimate_normals:
        pcd.estimate_normals(
            search_param=o3d.geometry.KDTreeSearchParamHybrid(
                radius=options.normal_radius,
                max_nn=options.normal_max_nn,
            )
        )
        pcd.normalize_normals()
        normals_estimated = bool(pcd.has_normals() and len(pcd.normals) == len(pcd.points))

        if options.orient_normals and normals_estimated and len(pcd.points) >= 4:
            k = min(options.normal_orientation_k, len(pcd.points) - 1)
            try:
                if k >= 3:
                    pcd.orient_normals_consistent_tangent_plane(k)
                else:
                    raise RuntimeError("Insufficient points for tangent-plane orientation.")
            except RuntimeError:
                aabb = pcd.get_axis_aligned_bounding_box()
                max_extent = float(np.max(aabb.get_extent()))
                camera_loc = np.asarray(aabb.get_center(), dtype=np.float64) + np.array(
                    [0.0, 0.0, max_extent + 1.0], dtype=np.float64
                )
                pcd.orient_normals_towards_camera_location(camera_location=camera_loc)
            normals_oriented = True

    output_file_size = _write_ply_atomically(pcd, output_ply_path)
    output_stats = compute_point_cloud_stats(pcd)

    return {
        "input_stats": input_stats.model_dump(),
        "output_stats": output_stats.model_dump(),
        "downsampled_points_removed": downsampled_points_removed,
        "removed_outliers_count": removed_outliers_count,
        "normals_estimated": normals_estimated,
        "normals_oriented": normals_oriented,
        "output_file_size": output_file_size,
    }


def _to_job_response(record: dict) -> PointCloudJobResponse:
    return PointCloudJobResponse(
        job_id=UUID(record["job_id"]),
        project_id=UUID(record["project_id"]),
        status=record["status"],
        stage=record["stage"],
        original_filename=record["original_filename"],
        input_format=record["input_format"],
        input_file_size=record["input_file_size"],
        created_at=datetime.fromisoformat(record["created_at"]),
        started_at=(
            datetime.fromisoformat(record["started_at"]) if record.get("started_at") else None
        ),
        completed_at=(
            datetime.fromisoformat(record["completed_at"]) if record.get("completed_at") else None
        ),
        parameters=PointCloudProcessingOptions(**record["parameters"]),
        input_stats=(
            PointCloudStats(**record["input_stats"]) if record.get("input_stats") else None
        ),
        output_stats=(
            PointCloudStats(**record["output_stats"]) if record.get("output_stats") else None
        ),
        removed_outliers_count=record.get("removed_outliers_count", 0),
        downsampled_points_removed=record.get("downsampled_points_removed", 0),
        normals_estimated=record.get("normals_estimated", False),
        normals_oriented=record.get("normals_oriented", False),
        workspace_relative_path=record["workspace_relative_path"],
        output_relative_path=record.get("output_relative_path"),
        error_message=record.get("error_message"),
    )


def _update_job_record(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    **updates: object,
) -> None:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.pointclouds_meta_file, [])
        if not isinstance(records, list):
            records = []
        for record in records:
            if record.get("job_id") == str(job_id):
                record.update(updates)
                break
        atomic_write_json(project_paths.pointclouds_meta_file, records)


async def create_pointcloud_job(
    settings: Settings,
    project_id: UUID,
    upload_file: UploadFile,
    options: PointCloudProcessingOptions,
) -> tuple[PointCloudJobResponse, Path, PointCloudFormat]:
    """Validate and stream an uploaded point cloud, creating an isolated processing job."""
    project_paths = require_existing_project(settings, project_id)

    safe_original = sanitize_original_filename(upload_file.filename)
    ext = Path(safe_original).suffix.lower()
    fmt = SUPPORTED_POINTCLOUD_EXTENSIONS.get(ext)
    if fmt is None:
        await upload_file.close()
        supported = ", ".join(sorted(SUPPORTED_POINTCLOUD_EXTENSIONS))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported point-cloud extension '{ext or '(none)'}'. Supported: {supported}.",
        )

    job_id = uuid4()
    job_paths = get_pointcloud_job_paths(settings, project_id, job_id)
    ensure_pointcloud_job_directories(job_paths)

    input_path, input_file_size = await _stream_pointcloud_upload(
        upload_file=upload_file,
        dest_dir=job_paths.input_dir,
        ext=ext,
        fmt=fmt,
        max_file_size=settings.max_pointcloud_file_size_bytes,
        chunk_size=settings.upload_chunk_size_bytes,
    )

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "job_id": str(job_id),
        "project_id": str(project_id),
        "status": "queued",
        "stage": "queued",
        "original_filename": safe_original,
        "input_format": fmt,
        "input_file_size": input_file_size,
        "created_at": now_iso,
        "started_at": None,
        "completed_at": None,
        "parameters": options.model_dump(),
        "input_stats": None,
        "output_stats": None,
        "removed_outliers_count": 0,
        "downsampled_points_removed": 0,
        "normals_estimated": False,
        "normals_oriented": False,
        "output_file_size": None,
        "workspace_relative_path": job_paths.workspace_relative_path,
        "output_relative_path": None,
        "error_message": None,
    }

    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.pointclouds_meta_file, [])
        if not isinstance(records, list):
            records = []
        records.append(record)
        atomic_write_json(project_paths.pointclouds_meta_file, records)

    return _to_job_response(record), input_path, fmt


def run_pointcloud_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    input_path: Path,
    input_format: PointCloudFormat,
    options: PointCloudProcessingOptions,
) -> None:
    """Execute Open3D point-cloud processing for a queued job and persist results."""
    try:
        job_paths: PointCloudJobPaths = get_pointcloud_job_paths(settings, project_id, job_id)
        ensure_pointcloud_job_directories(job_paths)
        safe_input = ensure_within_base(input_path, job_paths.input_dir)

        _update_job_record(
            settings,
            project_id,
            job_id,
            status="processing",
            stage="processing",
            started_at=datetime.now(timezone.utc).isoformat(),
        )

        result = process_point_cloud_file(
            input_path=safe_input,
            input_format=input_format,
            output_ply_path=job_paths.output_ply_file,
            options=options,
        )

        _update_job_record(
            settings,
            project_id,
            job_id,
            status="completed",
            stage="completed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            input_stats=result["input_stats"],
            output_stats=result["output_stats"],
            removed_outliers_count=result["removed_outliers_count"],
            downsampled_points_removed=result["downsampled_points_removed"],
            normals_estimated=result["normals_estimated"],
            normals_oriented=result["normals_oriented"],
            output_file_size=result["output_file_size"],
            output_relative_path=job_paths.output_relative_path,
            error_message=None,
        )
    except Exception as exc:
        logger.exception("Point-cloud processing job %s failed for project %s", job_id, project_id)
        _update_job_record(
            settings,
            project_id,
            job_id,
            status="failed",
            stage="failed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            error_message=str(exc) or "Point-cloud processing failed.",
        )


def create_and_run_pointcloud_from_bytes(
    settings: Settings,
    project_id: UUID,
    ply_bytes: bytes,
    original_filename: str,
    options: PointCloudProcessingOptions,
) -> PointCloudJobResponse:
    """Create, execute synchronously, and persist an Open3D point-cloud job from internal PLY bytes."""
    project_paths = require_existing_project(settings, project_id)
    job_id = uuid4()
    job_paths = get_pointcloud_job_paths(settings, project_id, job_id)
    ensure_pointcloud_job_directories(job_paths)

    safe_name = sanitize_original_filename(original_filename)
    input_path = ensure_within_base(job_paths.input_dir / f"input_{job_id}.ply", job_paths.input_dir)
    input_path.write_bytes(ply_bytes)

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "job_id": str(job_id),
        "project_id": str(project_id),
        "status": "queued",
        "stage": "queued",
        "original_filename": safe_name,
        "input_format": "ply",
        "input_file_size": len(ply_bytes),
        "created_at": now_iso,
        "started_at": None,
        "completed_at": None,
        "parameters": options.model_dump(),
        "input_stats": None,
        "output_stats": None,
        "removed_outliers_count": 0,
        "downsampled_points_removed": 0,
        "normals_estimated": False,
        "normals_oriented": False,
        "output_file_size": None,
        "workspace_relative_path": job_paths.workspace_relative_path,
        "output_relative_path": None,
        "error_message": None,
    }
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.pointclouds_meta_file, [])
        if not isinstance(records, list):
            records = []
        records.append(record)
        atomic_write_json(project_paths.pointclouds_meta_file, records)

    run_pointcloud_job(
        settings=settings,
        project_id=project_id,
        job_id=job_id,
        input_path=input_path,
        input_format="ply",
        options=options,
    )
    return get_pointcloud_job(settings=settings, project_id=project_id, job_id=job_id)


def list_pointcloud_jobs(settings: Settings, project_id: UUID) -> PointCloudJobListResponse:
    """List all point-cloud processing jobs for a project sorted newest first."""
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.pointclouds_meta_file, [])
    if not isinstance(records, list):
        records = []

    jobs = [_to_job_response(record) for record in records]
    jobs.sort(key=lambda item: item.created_at, reverse=True)
    return PointCloudJobListResponse(project_id=project_id, total=len(jobs), jobs=jobs)


def _find_pointcloud_record(settings: Settings, project_id: UUID, job_id: UUID) -> dict:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.pointclouds_meta_file, [])
    if not isinstance(records, list):
        records = []

    for record in records:
        if record.get("job_id") == str(job_id) and record.get("project_id") == str(project_id):
            return record

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Point-cloud job '{job_id}' was not found in project '{project_id}'.",
    )


def get_pointcloud_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> PointCloudJobResponse:
    """Retrieve status and statistics for a single point-cloud processing job."""
    record = _find_pointcloud_record(settings, project_id, job_id)
    return _to_job_response(record)


def get_pointcloud_output_metadata(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> PointCloudOutputMetadataResponse:
    """Retrieve validated processed PLY metadata for a completed point-cloud job."""
    record = _find_pointcloud_record(settings, project_id, job_id)
    job_status = record.get("status")

    if job_status in ACTIVE_POINTCLOUD_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Point-cloud job '{job_id}' is not finished yet "
                f"(current status: '{job_status}')."
            ),
        )

    if job_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Point-cloud job '{job_id}' failed: "
                f"{record.get('error_message') or 'Unknown error.'}"
            ),
        )

    job_paths = get_pointcloud_job_paths(settings, project_id, job_id)
    if not job_paths.output_ply_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Processed PLY output for job '{job_id}' was not found.",
        )

    return PointCloudOutputMetadataResponse(
        job_id=job_id,
        project_id=project_id,
        original_filename=record["original_filename"],
        input_format=record["input_format"],
        input_file_size=record["input_file_size"],
        output_filename=job_paths.output_ply_file.name,
        output_format="ply",
        output_file_size=int(job_paths.output_ply_file.stat().st_size),
        output_relative_path=job_paths.output_relative_path,
        input_stats=PointCloudStats(**record["input_stats"]),
        output_stats=PointCloudStats(**record["output_stats"]),
        removed_outliers_count=record.get("removed_outliers_count", 0),
        downsampled_points_removed=record.get("downsampled_points_removed", 0),
        normals_estimated=record.get("normals_estimated", False),
        normals_oriented=record.get("normals_oriented", False),
        parameters=PointCloudProcessingOptions(**record["parameters"]),
    )


def get_pointcloud_output_file(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> Path:
    """Validate completed job ownership and return the processed PLY file path."""
    get_pointcloud_output_metadata(settings=settings, project_id=project_id, job_id=job_id)
    job_paths = get_pointcloud_job_paths(settings, project_id, job_id)
    return ensure_within_base(job_paths.output_ply_file, job_paths.output_dir)
