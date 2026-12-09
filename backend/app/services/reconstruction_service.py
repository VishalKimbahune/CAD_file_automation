"""Persistent JSON job management and orchestration for hybrid reconstruction engines."""

from datetime import datetime, timezone
import logging
import threading
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from ..core.config import Settings
from ..schemas.reconstruction import (
    ReconstructionEngineType,
    ReconstructionJobListResponse,
    ReconstructionJobResponse,
    ReconstructionResultResponse,
)
from .colmap_service import validate_sparse_reconstruction
from .engines import (
    GPU_MODEL_EXECUTION_LOCK,
    get_reconstruction_engine,
    validate_engine_ready_for_job,
)
from .media_prep_service import prepare_project_media
from .project_service import require_existing_project
from .storage_service import (
    atomic_write_json,
    ensure_colmap_job_directories,
    get_colmap_job_paths,
    read_json_file,
)

logger = logging.getLogger(__name__)

ACTIVE_JOB_STATUSES = frozenset(
    {
        "queued",
        "preparing",
        "feature_extraction",
        "feature_matching",
        "sparse_reconstruction",
    }
)

_LOCK_REGISTRY_GUARD = threading.Lock()
_PROJECT_LOCKS: dict[str, threading.Lock] = {}


def _get_project_lock(project_id: UUID) -> threading.Lock:
    key = str(project_id)
    with _LOCK_REGISTRY_GUARD:
        lock = _PROJECT_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PROJECT_LOCKS[key] = lock
        return lock


def _to_job_response(record: dict) -> ReconstructionJobResponse:
    return ReconstructionJobResponse(
        job_id=UUID(record["job_id"]),
        project_id=UUID(record["project_id"]),
        engine=record.get("engine", "colmap"),
        engine_kind=record.get("engine_kind", "traditional_sfm"),
        status=record["status"],
        stage=record["stage"],
        created_at=datetime.fromisoformat(record["created_at"]),
        started_at=(
            datetime.fromisoformat(record["started_at"]) if record.get("started_at") else None
        ),
        completed_at=(
            datetime.fromisoformat(record["completed_at"]) if record.get("completed_at") else None
        ),
        input_image_count=record.get("input_image_count", 0),
        extracted_video_frame_count=record.get("extracted_video_frame_count", 0),
        prepared_image_count=record.get("prepared_image_count", 0),
        workspace_relative_path=record["workspace_relative_path"],
        sparse_output_relative_path=record.get("sparse_output_relative_path"),
        error_message=record.get("error_message"),
    )


def _update_job_record(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    **updates: object,
) -> None:
    """Thread-safely update a persisted job entry in metadata/reconstructions.json."""
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.reconstructions_meta_file, [])
        if not isinstance(records, list):
            records = []

        for record in records:
            if record.get("job_id") == str(job_id):
                record.update(updates)
                break

        atomic_write_json(project_paths.reconstructions_meta_file, records)


def create_reconstruction_job(
    settings: Settings,
    project_id: UUID,
    engine_id: ReconstructionEngineType | None = None,
) -> ReconstructionJobResponse:
    """Validate project readiness, engine availability/policy, and queue a job."""
    selected_engine_id = engine_id or settings.default_reconstruction_engine
    engine = validate_engine_ready_for_job(settings, selected_engine_id)

    project_paths = require_existing_project(settings, project_id)

    uploads = read_json_file(project_paths.uploads_meta_file, [])
    if not isinstance(uploads, list) or len(uploads) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project has no uploaded images or videos to reconstruct.",
        )

    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.reconstructions_meta_file, [])
        if not isinstance(records, list):
            records = []

        for existing in records:
            if existing.get("status") in ACTIVE_JOB_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Project '{project_id}' already has an active reconstruction job "
                        f"('{existing.get('job_id')}')."
                    ),
                )

        job_id = uuid4()
        job_paths = get_colmap_job_paths(settings, project_id, job_id)
        now_iso = datetime.now(timezone.utc).isoformat()

        record = {
            "job_id": str(job_id),
            "project_id": str(project_id),
            "engine": engine.engine_id,
            "engine_kind": engine.engine_kind,
            "status": "queued",
            "stage": "queued",
            "created_at": now_iso,
            "started_at": None,
            "completed_at": None,
            "input_image_count": 0,
            "extracted_video_frame_count": 0,
            "prepared_image_count": 0,
            "workspace_relative_path": job_paths.workspace_relative_path,
            "sparse_output_relative_path": None,
            "summary": None,
            "error_message": None,
        }
        records.append(record)
        atomic_write_json(project_paths.reconstructions_meta_file, records)

    return _to_job_response(record)


def run_reconstruction_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> None:
    """Execute media preparation and the selected reconstruction engine in the background."""
    try:
        record = _find_job_record(settings, project_id, job_id)
        engine_id: ReconstructionEngineType = record.get(
            "engine", settings.default_reconstruction_engine
        )
        engine = get_reconstruction_engine(engine_id)

        project_paths = require_existing_project(settings, project_id)
        job_paths = get_colmap_job_paths(settings, project_id, job_id)
        ensure_colmap_job_directories(job_paths)

        _update_job_record(
            settings,
            project_id,
            job_id,
            status="preparing",
            stage="preparing",
            started_at=datetime.now(timezone.utc).isoformat(),
        )

        media_summary = prepare_project_media(
            settings=settings,
            project_paths=project_paths,
            job_paths=job_paths,
        )
        _update_job_record(
            settings,
            project_id,
            job_id,
            input_image_count=media_summary.input_image_count,
            extracted_video_frame_count=media_summary.extracted_video_frame_count,
            prepared_image_count=media_summary.total_usable_images,
        )

        def on_stage(stage_name: str) -> None:
            _update_job_record(
                settings,
                project_id,
                job_id,
                status=stage_name,
                stage=stage_name,
            )

        if engine.requires_gpu and not settings.allow_concurrent_gpu_models:
            with GPU_MODEL_EXECUTION_LOCK:
                summary = engine.run(settings=settings, job_paths=job_paths, on_stage=on_stage)
        else:
            summary = engine.run(settings=settings, job_paths=job_paths, on_stage=on_stage)

        _update_job_record(
            settings,
            project_id,
            job_id,
            status="completed",
            stage="completed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            sparse_output_relative_path=job_paths.sparse_relative_path,
            summary=summary.model_dump(),
            error_message=None,
        )
    except Exception as exc:
        logger.exception("Reconstruction job %s failed for project %s", job_id, project_id)
        _update_job_record(
            settings,
            project_id,
            job_id,
            status="failed",
            stage="failed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            error_message=str(exc) or "Reconstruction job failed.",
        )


def list_reconstruction_jobs(
    settings: Settings,
    project_id: UUID,
) -> ReconstructionJobListResponse:
    """List all reconstruction jobs for a project sorted newest first."""
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.reconstructions_meta_file, [])
    if not isinstance(records, list):
        records = []

    jobs = [_to_job_response(record) for record in records]
    jobs.sort(key=lambda item: item.created_at, reverse=True)
    return ReconstructionJobListResponse(
        project_id=project_id,
        total=len(jobs),
        jobs=jobs,
    )


def _find_job_record(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> dict:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.reconstructions_meta_file, [])
    if not isinstance(records, list):
        records = []

    for record in records:
        if record.get("job_id") == str(job_id) and record.get("project_id") == str(project_id):
            return record

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Reconstruction job '{job_id}' was not found in project '{project_id}'.",
    )


def get_reconstruction_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> ReconstructionJobResponse:
    """Retrieve a single reconstruction job's current status and progress."""
    record = _find_job_record(settings, project_id, job_id)
    return _to_job_response(record)


def get_reconstruction_result(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> ReconstructionResultResponse:
    """Return validated common reconstruction summary for a completed job."""
    record = _find_job_record(settings, project_id, job_id)
    job_status = record.get("status")

    if job_status in ACTIVE_JOB_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Reconstruction job '{job_id}' is not finished yet "
                f"(current status: '{job_status}')."
            ),
        )

    if job_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Reconstruction job '{job_id}' failed: "
                f"{record.get('error_message') or 'Unknown error.'}"
            ),
        )

    job_paths = get_colmap_job_paths(settings, project_id, job_id)
    summary = validate_sparse_reconstruction(
        sparse_dir=job_paths.sparse,
        sparse_relative_path=job_paths.sparse_relative_path,
    )

    return ReconstructionResultResponse(
        job_id=job_id,
        project_id=project_id,
        engine=summary.engine,
        engine_kind=summary.engine_kind,
        output_representation=summary.output_representation,
        coordinate_frame=summary.coordinate_frame,
        scale_calibrated=summary.scale_calibrated,
        alignment_required_for_fusion=True,
        postprocessing_target="open3d",
        status="completed",
        model_name=summary.model_name,
        format=summary.format,
        num_cameras=summary.num_cameras,
        num_registered_images=summary.num_registered_images,
        num_sparse_points=summary.num_sparse_points,
        sparse_model_relative_path=summary.sparse_model_relative_path,
        files_present=summary.files_present,
    )
