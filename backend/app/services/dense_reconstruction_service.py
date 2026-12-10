"""Persistent job management, quality validation, and orchestration for dense MVS reconstruction."""

from datetime import datetime, timezone
import logging
from pathlib import Path
import threading
import time
from uuid import UUID, uuid4

from fastapi import HTTPException, status
import numpy as np
import open3d as o3d

from ..core.config import Settings
from ..schemas.dense import (
    DenseQualityReport,
    DenseReconstructionJobListResponse,
    DenseReconstructionJobResponse,
    DenseReconstructionOptions,
    SparseReadinessAssessment,
)
from ..schemas.pointcloud import BoundingBoxStats
from .colmap_service import ColmapPipelineError, validate_sparse_reconstruction
from .dense_engines import DenseMvsError, get_dense_engine
from .project_service import require_existing_project
from .reconstruction_service import ACTIVE_JOB_STATUSES as ACTIVE_SPARSE_STATUSES
from .storage_service import (
    atomic_write_json,
    ensure_dense_job_directories,
    ensure_within_base,
    get_colmap_job_paths,
    get_dense_job_paths,
    read_json_file,
)

logger = logging.getLogger(__name__)

ACTIVE_DENSE_STATUSES = frozenset(
    {"queued", "validating", "undistorting", "depth_estimation", "fusion", "evaluating"}
)

_LOCK_GUARD = threading.Lock()
_DENSE_LOCKS: dict[str, threading.Lock] = {}
_DENSE_COMPUTE_SEMAPHORE = threading.BoundedSemaphore(value=1)


def _get_project_lock(project_id: UUID) -> threading.Lock:
    key = str(project_id)
    with _LOCK_GUARD:
        lock = _DENSE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _DENSE_LOCKS[key] = lock
        return lock


def _find_sparse_record(settings: Settings, project_id: UUID, sparse_job_id: UUID) -> dict:
    project_paths = require_existing_project(settings, project_id)
    records = read_json_file(project_paths.reconstructions_meta_file, [])
    if not isinstance(records, list):
        records = []
    for record in records:
        if record.get("job_id") == str(sparse_job_id) and record.get("project_id") == str(project_id):
            return record
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Source sparse reconstruction job '{sparse_job_id}' was not found in project '{project_id}'.",
    )


def assess_sparse_reconstruction_for_dense(
    settings: Settings,
    project_id: UUID,
    source_reconstruction_job_id: UUID,
    min_registered_cameras: int | None = None,
    min_sparse_points: int | None = None,
) -> SparseReadinessAssessment:
    """Inspect a sparse SfM reconstruction and assess whether camera poses and points support MVS."""
    record = _find_sparse_record(settings, project_id, source_reconstruction_job_id)
    sparse_status = record.get("status")
    if sparse_status in ACTIVE_SPARSE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Source sparse reconstruction '{source_reconstruction_job_id}' is not finished yet "
                f"(status: '{sparse_status}')."
            ),
        )
    if sparse_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Source sparse reconstruction '{source_reconstruction_job_id}' failed: "
                f"{record.get('error_message') or 'Unknown error.'}"
            ),
        )

    colmap_paths = get_colmap_job_paths(settings, project_id, source_reconstruction_job_id)
    try:
        summary = validate_sparse_reconstruction(
            sparse_dir=colmap_paths.sparse,
            sparse_relative_path=colmap_paths.sparse_relative_path,
        )
    except ColmapPipelineError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Source sparse model validation failed: {exc}",
        ) from exc

    input_photos = max(
        int(record.get("prepared_image_count") or 0),
        int(record.get("input_image_count") or 0),
    )
    registered = int(summary.num_registered_images)
    unregistered = max(0, input_photos - registered)
    sparse_points = int(summary.num_sparse_points)
    reg_ratio = round(min(1.0, registered / max(input_photos, 1)), 4)

    req_cams = (
        min_registered_cameras
        if min_registered_cameras is not None
        else settings.dense_min_registered_cameras
    )
    req_pts = min_sparse_points if min_sparse_points is not None else settings.dense_min_sparse_points

    warnings: list[str] = []
    blockers: list[str] = []
    recommendations: list[str] = []

    if not colmap_paths.images.is_dir():
        blockers.append("Prepared reconstruction image directory is missing on disk.")
    if registered < req_cams:
        blockers.append(
            f"Only {registered} camera(s) registered in sparse SfM (minimum {req_cams} required for multi-view dense depth)."
        )
    if sparse_points < req_pts:
        blockers.append(
            f"Only {sparse_points} sparse 3D point(s) triangulated (minimum {req_pts} recommended before dense fusion)."
        )
    if unregistered > 0:
        warnings.append(
            f"{unregistered} of {input_photos} input photograph(s) failed sparse registration and cannot contribute to dense stereo."
        )
    if reg_ratio < 0.6:
        warnings.append(
            f"Low camera registration ratio ({reg_ratio * 100:.0f}%); missing viewpoints will leave large surface gaps."
        )
    if not summary.scale_calibrated:
        warnings.append(
            "Sparse SfM coordinate frame has arbitrary uncalibrated scale; dense points inherit this exact uncalibrated frame."
        )

    if blockers or reg_ratio < 0.6:
        recommendations.extend(
            [
                "Capture 15-40+ sharp, un-recompressed photographs around 360 deg (10-20 deg steps) with 60-80% overlap between adjacent views.",
                "Maintain uniform diffuse lighting and avoid glossy/reflective highlights or messaging-app image recompression.",
                "Re-run sparse SfM once sufficient multi-angle views register (>= 80% registration recommended).",
            ]
        )

    return SparseReadinessAssessment(
        project_id=project_id,
        source_reconstruction_job_id=source_reconstruction_job_id,
        suitable_for_dense=(len(blockers) == 0),
        input_photographs=input_photos,
        registered_cameras=registered,
        rejected_or_unregistered_photographs=unregistered,
        sparse_point_count=sparse_points,
        registration_ratio=reg_ratio,
        coordinate_frame=summary.coordinate_frame,
        warnings=warnings,
        blocking_reasons=blockers,
        recommendations=recommendations,
    )


def _to_job_response(record: dict) -> DenseReconstructionJobResponse:
    qr_raw = record.get("quality_report")
    return DenseReconstructionJobResponse(
        job_id=UUID(record["job_id"]),
        project_id=UUID(record["project_id"]),
        source_reconstruction_job_id=UUID(record["source_reconstruction_job_id"]),
        engine=record.get("engine", "colmap_mvs"),
        status=record["status"],
        stage=record["stage"],
        created_at=datetime.fromisoformat(record["created_at"]),
        started_at=(
            datetime.fromisoformat(record["started_at"]) if record.get("started_at") else None
        ),
        completed_at=(
            datetime.fromisoformat(record["completed_at"]) if record.get("completed_at") else None
        ),
        options=DenseReconstructionOptions(**record["options"]),
        quality_report=DenseQualityReport(**qr_raw) if qr_raw else None,
        workspace_relative_path=record["workspace_relative_path"],
        output_ply_relative_path=record.get("output_ply_relative_path"),
        error_message=record.get("error_message"),
    )


def _update_dense_record(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    **updates: object,
) -> None:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.dense_meta_file, [])
        if not isinstance(records, list):
            records = []
        for record in records:
            if record.get("job_id") == str(job_id):
                record.update(updates)
                break
        atomic_write_json(project_paths.dense_meta_file, records)


def create_dense_reconstruction_job(
    settings: Settings,
    project_id: UUID,
    source_reconstruction_job_id: UUID,
    options: DenseReconstructionOptions,
) -> DenseReconstructionJobResponse:
    """Validate project, sparse readiness, engine compatibility, and concurrency before queuing MVS."""
    project_paths = require_existing_project(settings, project_id)

    assessment = assess_sparse_reconstruction_for_dense(
        settings=settings,
        project_id=project_id,
        source_reconstruction_job_id=source_reconstruction_job_id,
        min_registered_cameras=options.min_registered_cameras,
        min_sparse_points=options.min_sparse_points,
    )
    if not assessment.suitable_for_dense:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=" ".join(assessment.blocking_reasons),
        )

    engine = get_dense_engine(options.engine)
    caps = engine.check_capabilities(settings)
    if not caps.can_run_dense:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=caps.detail,
        )

    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.dense_meta_file, [])
        if not isinstance(records, list):
            records = []
        for existing in records:
            if existing.get("status") in ACTIVE_DENSE_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"A dense reconstruction job ('{existing.get('job_id')}') is already active in this project.",
                )

        job_id = uuid4()
        job_paths = get_dense_job_paths(settings, project_id, job_id)
        ensure_dense_job_directories(job_paths)

        record = {
            "job_id": str(job_id),
            "project_id": str(project_id),
            "source_reconstruction_job_id": str(source_reconstruction_job_id),
            "engine": options.engine,
            "status": "queued",
            "stage": "queued",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "started_at": None,
            "completed_at": None,
            "options": options.model_dump(),
            "quality_report": None,
            "workspace_relative_path": job_paths.workspace_relative_path,
            "output_ply_relative_path": None,
            "error_message": None,
        }
        records.append(record)
        atomic_write_json(project_paths.dense_meta_file, records)

    return _to_job_response(record)


def _evaluate_dense_ply(ply_path: Path) -> tuple[int, bool, bool, BoundingBoxStats]:
    """Load dense PLY output read-only with Open3D without altering coordinates or scale."""
    if not ply_path.is_file() or ply_path.stat().st_size == 0:
        raise DenseMvsError("Dense MVS did not produce a valid non-empty PLY file.")

    pcd = o3d.io.read_point_cloud(str(ply_path))
    if pcd is None or pcd.is_empty():
        raise DenseMvsError("Dense PLY point cloud contains zero points.")

    pts = np.asarray(pcd.points, dtype=np.float64)
    if len(pts) == 0 or not np.all(np.isfinite(pts)):
        raise DenseMvsError("Dense PLY point cloud contains non-finite coordinates.")

    min_b = np.min(pts, axis=0)
    max_b = np.max(pts, axis=0)
    extent = max_b - min_b
    center = 0.5 * (min_b + max_b)

    bbox = BoundingBoxStats(
        min_bound=[float(v) for v in min_b],
        max_bound=[float(v) for v in max_b],
        extent=[float(v) for v in extent],
        center=[float(v) for v in center],
    )
    return int(len(pts)), bool(pcd.has_colors()), bool(pcd.has_normals()), bbox


def run_dense_reconstruction_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    source_reconstruction_job_id: UUID,
    options: DenseReconstructionOptions,
) -> None:
    """Execute dense MVS reconstruction under global compute serialization."""
    started = time.monotonic()
    try:
        with _DENSE_COMPUTE_SEMAPHORE:
            job_paths = get_dense_job_paths(settings, project_id, job_id)
            ensure_dense_job_directories(job_paths)

            _update_dense_record(
                settings,
                project_id,
                job_id,
                status="validating",
                stage="validating",
                started_at=datetime.now(timezone.utc).isoformat(),
            )

            assessment = assess_sparse_reconstruction_for_dense(
                settings=settings,
                project_id=project_id,
                source_reconstruction_job_id=source_reconstruction_job_id,
                min_registered_cameras=options.min_registered_cameras,
                min_sparse_points=options.min_sparse_points,
            )
            if not assessment.suitable_for_dense:
                raise DenseMvsError(" ".join(assessment.blocking_reasons))

            colmap_paths = get_colmap_job_paths(settings, project_id, source_reconstruction_job_id)
            summary = validate_sparse_reconstruction(
                sparse_dir=colmap_paths.sparse,
                sparse_relative_path=colmap_paths.sparse_relative_path,
            )
            sparse_model_dir = ensure_within_base(
                colmap_paths.sparse / summary.model_name, colmap_paths.sparse
            )

            engine = get_dense_engine(options.engine)

            def _on_stage(stage: str) -> None:
                _update_dense_record(settings, project_id, job_id, status=stage, stage=stage)

            ply_path, engine_version = engine.run_dense(
                settings=settings,
                job_paths=job_paths,
                sparse_images_dir=colmap_paths.images,
                sparse_model_dir=sparse_model_dir,
                options=options,
                on_stage=_on_stage,
            )

            _update_dense_record(
                settings, project_id, job_id, status="evaluating", stage="evaluating"
            )
            dense_count, has_colors, has_normals, bbox = _evaluate_dense_ply(ply_path)
            duration = round(max(0.0, time.monotonic() - started), 3)

            warnings = list(assessment.warnings)
            if dense_count < assessment.sparse_point_count * 2:
                warnings.append(
                    "Dense point count did not substantially exceed sparse point count; texture or overlap may be limited."
                )

            quality_report = DenseQualityReport(
                input_photographs=assessment.input_photographs,
                registered_cameras=assessment.registered_cameras,
                rejected_or_unregistered_photographs=assessment.rejected_or_unregistered_photographs,
                dense_point_count=dense_count,
                has_colors=has_colors,
                has_normals=has_normals,
                bounding_box=bbox,
                coordinate_frame=summary.coordinate_frame,
                scale_calibrated=False,
                scale_modified=False,
                engine_id=options.engine,
                engine_version=engine_version,
                algorithm_parameters=options.model_dump(),
                processing_duration_seconds=duration,
                warnings=warnings,
            )

            _update_dense_record(
                settings,
                project_id,
                job_id,
                status="completed",
                stage="completed",
                completed_at=datetime.now(timezone.utc).isoformat(),
                quality_report=quality_report.model_dump(mode="json"),
                output_ply_relative_path=job_paths.output_ply_relative_path,
                error_message=None,
            )
    except Exception as exc:
        logger.exception("Dense MVS job %s failed for project %s", job_id, project_id)
        try:
            job_paths = get_dense_job_paths(settings, project_id, job_id)
            if job_paths.output_ply_file.exists():
                job_paths.output_ply_file.unlink(missing_ok=True)
        except Exception:
            pass

        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        _update_dense_record(
            settings,
            project_id,
            job_id,
            status="failed",
            stage="failed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            output_ply_relative_path=None,
            error_message=detail or "Dense reconstruction failed.",
        )


def list_dense_jobs(settings: Settings, project_id: UUID) -> DenseReconstructionJobListResponse:
    """List dense MVS jobs for a project sorted newest first."""
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.dense_meta_file, [])
    if not isinstance(records, list):
        records = []

    jobs = [_to_job_response(record) for record in records]
    jobs.sort(key=lambda item: item.created_at, reverse=True)
    return DenseReconstructionJobListResponse(project_id=project_id, total=len(jobs), jobs=jobs)


def _find_dense_record(settings: Settings, project_id: UUID, job_id: UUID) -> dict:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.dense_meta_file, [])
    if not isinstance(records, list):
        records = []

    for record in records:
        if record.get("job_id") == str(job_id) and record.get("project_id") == str(project_id):
            return record

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Dense reconstruction job '{job_id}' was not found in project '{project_id}'.",
    )


def get_dense_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> DenseReconstructionJobResponse:
    """Retrieve status, progress, and quality metrics for a dense MVS job."""
    record = _find_dense_record(settings, project_id, job_id)
    return _to_job_response(record)


def get_dense_output_file(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> Path:
    """Validate completed dense MVS job and return path to dense_points.ply."""
    record = _find_dense_record(settings, project_id, job_id)
    job_status = record.get("status")

    if job_status in ACTIVE_DENSE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Dense reconstruction job '{job_id}' is still running (status: '{job_status}').",
        )
    if job_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Dense reconstruction job '{job_id}' failed: {record.get('error_message') or 'Unknown error.'}",
        )

    job_paths = get_dense_job_paths(settings, project_id, job_id)
    ply_path = ensure_within_base(job_paths.output_ply_file, job_paths.fused_dir)
    if not ply_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dense PLY file for job '{job_id}' was not found on disk.",
        )
    return ply_path
