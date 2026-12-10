"""Persistent JSON job management and orchestration for hybrid reconstruction engines."""

from datetime import datetime, timezone
import logging
from pathlib import Path
import threading
from uuid import UUID, uuid4

from fastapi import HTTPException, status
import numpy as np
import open3d as o3d

from ..core.config import Settings
from ..schemas.features import FeatureRecognitionOptions
from ..schemas.mesh import MeshReconstructionOptions
from ..schemas.pointcloud import PointCloudProcessingOptions
from ..schemas.reconstruction import (
    ReconstructionEngineType,
    ReconstructionJobListResponse,
    ReconstructionJobResponse,
    ReconstructionResultResponse,
    ReconstructionSummary,
)
from .architectural_service import analyze_indoor_room_geometry
from .colmap_service import (
    build_colored_points_ply,
    read_colmap_registered_image_names,
    read_colmap_sparse_points,
    validate_sparse_reconstruction,
)
from .engines import (
    GPU_MODEL_EXECUTION_LOCK,
    get_reconstruction_engine,
    validate_engine_ready_for_job,
)
from .feature_recognition_service import create_feature_job, run_feature_job
from .media_prep_service import prepare_project_media
from .mesh_service import create_and_run_mesh_from_pointcloud_job
from .pointcloud_service import create_and_run_pointcloud_from_bytes
from .project_service import require_existing_project
from .scene_classifier_service import SceneClassification, classify_project_scene
from .storage_service import (
    ColmapJobPaths,
    atomic_write_json,
    ensure_colmap_job_directories,
    ensure_within_base,
    get_colmap_job_paths,
    get_pointcloud_job_paths,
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


def _run_automatic_downstream_pipeline(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    job_paths: ColmapJobPaths,
    summary: ReconstructionSummary,
    scene: SceneClassification,
) -> None:
    """Automatically chain point-cloud cleanup, meshing, and scene analysis when valid geometry exists."""
    try:
        points = read_colmap_sparse_points(
            sparse_dir=job_paths.sparse,
            model_name=summary.model_name,
        )
    except Exception:
        return

    if len(points) < 30:
        return

    try:
        _update_job_record(
            settings,
            project_id,
            job_id,
            stage="cleaning_geometry",
        )
        xyz = np.array([[p[0], p[1], p[2]] for p in points], dtype=np.float64)
        pcd = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(xyz))
        aabb = pcd.get_axis_aligned_bounding_box()
        diag = max(float(np.linalg.norm(aabb.get_extent())), 1e-4)
        nn_dists = np.asarray(pcd.compute_nearest_neighbor_distance())
        med_d = float(np.median(nn_dists)) if len(nn_dists) > 0 else (diag / 100.0)
        normal_radius = round(min(99.0, max(med_d * 4.5, diag * 0.04, 1e-3)), 5)
        voxel_size = round(min(99.0, max(diag / 250.0, 1e-4)), 5) if len(points) >= 15000 else None

        ply_bytes = build_colored_points_ply(points)
        pcd_options = PointCloudProcessingOptions(
            voxel_size=voxel_size,
            enable_statistical_outlier_removal=True,
            stat_nb_neighbors=min(20, max(4, len(points) // 4)),
            stat_std_ratio=2.0,
            enable_radius_outlier_removal=False,
            estimate_normals=True,
            normal_radius=normal_radius,
            normal_max_nn=30,
            orient_normals=True,
            normal_orientation_k=min(10, max(3, len(points) // 5)),
        )
        pcd_job = create_and_run_pointcloud_from_bytes(
            settings=settings,
            project_id=project_id,
            ply_bytes=ply_bytes,
            original_filename=f"recon_{str(job_id)[:8]}.ply",
            options=pcd_options,
        )
        if pcd_job.status != "completed":
            return

        if scene.category == "indoor_room":
            pcd_paths = get_pointcloud_job_paths(settings, project_id, pcd_job.job_id)
            clean_pcd = o3d.io.read_point_cloud(str(pcd_paths.output_ply_file))
            clean_pts = np.asarray(clean_pcd.points, dtype=np.float64)
            arch_dir = ensure_within_base(
                settings.resolved_geometry_workspace_dir / str(project_id) / str(job_id),
                settings.resolved_geometry_workspace_dir,
            )
            analyze_indoor_room_geometry(
                project_id=project_id,
                reconstruction_job_id=job_id,
                points_xyz=clean_pts,
                data_basis="sparse_sfm_relative_scale",
                scale_calibrated=summary.scale_calibrated,
                output_dir=arch_dir,
            )

        _update_job_record(
            settings,
            project_id,
            job_id,
            stage="reconstructing_mesh",
        )
        mesh_algo = scene.recommended_mesh_algorithm
        if len(points) < 300 and mesh_algo == "ball_pivoting":
            mesh_algo = "poisson"
        mesh_options = MeshReconstructionOptions(
            algorithm=mesh_algo,
            poisson_depth=7 if len(points) < 10000 else 8,
            poisson_density_trim_quantile=0.15 if len(points) < 10000 else 0.05,
            preserve_sharp_features=True,
            export_preview_glb=True,
        )
        mesh_job = create_and_run_mesh_from_pointcloud_job(
            settings=settings,
            project_id=project_id,
            source_pointcloud_job_id=pcd_job.job_id,
            options=mesh_options,
        )
        if (
            mesh_job.status == "completed"
            and scene.category != "indoor_room"
            and mesh_job.quality_report is not None
            and 20 <= mesh_job.quality_report.vertex_count <= 50000
        ):
            _update_job_record(
                settings,
                project_id,
                job_id,
                stage="analyzing_scene",
            )
            feat_options = FeatureRecognitionOptions()
            feat_job, mesh_path, mesh_rel = create_feature_job(
                settings=settings,
                project_id=project_id,
                mesh_job_id=mesh_job.job_id,
                options=feat_options,
            )
            run_feature_job(
                settings=settings,
                project_id=project_id,
                job_id=feat_job.job_id,
                mesh_job_id=mesh_job.job_id,
                source_mesh_path=mesh_path,
                source_mesh_rel=mesh_rel,
                options=feat_options,
            )
    except Exception:
        logger.warning(
            "Downstream auto-chaining skipped/partial for reconstruction job %s", job_id, exc_info=True
        )


def run_reconstruction_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> None:
    """Execute media preparation, scene routing, reconstruction, and auto downstream chaining."""
    try:
        record = _find_job_record(settings, project_id, job_id)
        engine_id: ReconstructionEngineType = record.get(
            "engine", settings.default_reconstruction_engine
        )
        engine = get_reconstruction_engine(engine_id)

        project_paths = require_existing_project(settings, project_id)
        proj_meta = read_json_file(project_paths.project_meta_file, {})
        project_name = str(proj_meta.get("name", "")) if isinstance(proj_meta, dict) else ""
        project_desc = proj_meta.get("description") if isinstance(proj_meta, dict) else None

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
        scene = classify_project_scene(
            project_name=project_name,
            project_description=project_desc,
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

        if settings.auto_chain_pipeline:
            _run_automatic_downstream_pipeline(
                settings=settings,
                project_id=project_id,
                job_id=job_id,
                job_paths=job_paths,
                summary=summary,
                scene=scene,
            )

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


def get_reconstruction_sparse_ply(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> bytes:
    """Convert a completed COLMAP reconstruction's sparse points3D into binary PLY bytes read-only."""
    result = get_reconstruction_result(settings=settings, project_id=project_id, job_id=job_id)
    job_paths = get_colmap_job_paths(settings, project_id, job_id)
    points = read_colmap_sparse_points(
        sparse_dir=job_paths.sparse,
        model_name=result.model_name,
    )
    return build_colored_points_ply(points)


def get_reconstruction_inputs_summary(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> dict:
    """Map uploaded image files that were prepared/registered in a reconstruction job."""
    record = _find_job_record(settings, project_id, job_id)
    project_paths = require_existing_project(settings, project_id)
    uploads = read_json_file(project_paths.uploads_meta_file, [])
    if not isinstance(uploads, list):
        uploads = []

    job_created_at = datetime.fromisoformat(record["created_at"])
    image_uploads = [
        item
        for item in uploads
        if item.get("media_type") == "image"
        and datetime.fromisoformat(item["uploaded_at"]) <= job_created_at
    ]
    input_file_ids = [item["file_id"] for item in image_uploads]

    registered_names: list[str] = []
    registered_file_ids: list[str] = []
    if record.get("status") == "completed":
        try:
            job_paths = get_colmap_job_paths(settings, project_id, job_id)
            summary = validate_sparse_reconstruction(
                sparse_dir=job_paths.sparse,
                sparse_relative_path=job_paths.sparse_relative_path,
            )
            registered_names = read_colmap_registered_image_names(
                sparse_dir=job_paths.sparse,
                model_name=summary.model_name,
            )
            for name in registered_names:
                if name.startswith("img_") and name.endswith(".jpg"):
                    idx_str = name[4:-4]
                    if idx_str.isdigit():
                        idx = int(idx_str) - 1
                        if 0 <= idx < len(image_uploads):
                            registered_file_ids.append(image_uploads[idx]["file_id"])
        except Exception:
            pass

    return {
        "project_id": str(project_id),
        "job_id": str(job_id),
        "input_file_ids": input_file_ids,
        "registered_file_ids": registered_file_ids,
        "registered_image_names": registered_names,
    }


def list_reconstruction_prepared_images(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> dict:
    """List prepared photos and extracted video frames with quality & timestamp metadata."""
    _find_job_record(settings, project_id, job_id)
    job_paths = get_colmap_job_paths(settings, project_id, job_id)

    prep_meta_path = ensure_within_base(job_paths.workspace / "prepared_media.json", job_paths.workspace)
    prep_meta = read_json_file(prep_meta_path, {}) if prep_meta_path.is_file() else {}
    meta_by_name = {
        str(m.get("filename")): m
        for m in prep_meta.get("images", [])
        if isinstance(m, dict) and m.get("filename")
    }

    items: list[dict] = []
    if job_paths.images.is_dir():
        for entry in sorted(job_paths.images.iterdir(), key=lambda p: p.name):
            if not entry.is_file():
                continue
            if entry.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            safe_file = ensure_within_base(entry, job_paths.images)
            kind = "video_frame" if safe_file.name.startswith("vid_") else "prepared_photo"
            extra = meta_by_name.get(safe_file.name, {})
            items.append(
                {
                    "filename": safe_file.name,
                    "kind": extra.get("kind", kind),
                    "file_size": int(safe_file.stat().st_size),
                    "width": extra.get("width"),
                    "height": extra.get("height"),
                    "blur_score": extra.get("blur_score"),
                    "timestamp_ms": extra.get("timestamp_ms"),
                    "source_frame_index": extra.get("source_frame_index"),
                    "source_filename": extra.get("source_filename"),
                }
            )

    return {
        "project_id": str(project_id),
        "job_id": str(job_id),
        "count": len(items),
        "images": items,
    }


def get_reconstruction_prepared_image_file(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    filename: str,
    thumbnail: bool = False,
) -> Path:
    """Return a validated path to a prepared image or cached thumbnail inside the job workspace."""
    _find_job_record(settings, project_id, job_id)
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid prepared image filename.",
        )

    job_paths = get_colmap_job_paths(settings, project_id, job_id)
    if thumbnail:
        thumbs_dir = ensure_within_base(job_paths.workspace / "thumbnails", job_paths.workspace)
        thumb_target = ensure_within_base(thumbs_dir / f"thumb_{filename}", thumbs_dir)
        if thumb_target.is_file():
            return thumb_target

    target = ensure_within_base(job_paths.images / filename, job_paths.images)
    if not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Prepared image '{filename}' was not found for this job.",
        )
    return target


def get_reconstruction_media_analysis(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> dict:
    """Return prepared video diagnostics and automatic scene classification for a job."""
    _find_job_record(settings, project_id, job_id)
    job_paths = get_colmap_job_paths(settings, project_id, job_id)

    prep_path = ensure_within_base(job_paths.workspace / "prepared_media.json", job_paths.workspace)
    scene_path = ensure_within_base(job_paths.workspace / "scene_classification.json", job_paths.workspace)

    return {
        "project_id": str(project_id),
        "job_id": str(job_id),
        "prepared_media": read_json_file(prep_path, None) if prep_path.is_file() else None,
        "scene_classification": read_json_file(scene_path, None) if scene_path.is_file() else None,
    }


def get_reconstruction_architectural_report(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> dict:
    """Return architectural room analysis generated for an indoor room reconstruction job."""
    _find_job_record(settings, project_id, job_id)
    geom_base = settings.resolved_geometry_workspace_dir
    report_dir = ensure_within_base(geom_base / str(project_id) / str(job_id), geom_base)
    report_path = ensure_within_base(report_dir / "architectural_report.json", report_dir)
    if not report_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No architectural room report has been generated for this reconstruction job.",
        )
    data = read_json_file(report_path, None)
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Architectural room report is unavailable.",
        )
    return data


def get_reconstruction_logs_summary(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    max_lines: int = 80,
) -> dict:
    """Read tail lines of COLMAP stage logs safely without exposing server filesystem paths."""
    _find_job_record(settings, project_id, job_id)
    job_paths = get_colmap_job_paths(settings, project_id, job_id)

    stages: list[dict] = []
    for stage_name in ("feature_extraction", "feature_matching", "sparse_reconstruction"):
        log_path = ensure_within_base(job_paths.logs / f"{stage_name}.log", job_paths.logs)
        if not log_path.is_file():
            continue
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        tail = "\n".join(lines[-max_lines:])
        stages.append(
            {
                "stage": stage_name,
                "line_count": len(lines),
                "tail": tail,
            }
        )

    return {
        "project_id": str(project_id),
        "job_id": str(job_id),
        "stages": stages,
    }
