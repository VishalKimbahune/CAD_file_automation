"""Persistent job orchestration and modular pipeline for geometric feature recognition."""

from datetime import datetime, timezone
import logging
from pathlib import Path
import threading
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from ..core.config import Settings
from ..schemas.features import (
    CoordinateSystemInfo,
    FeatureProvenance,
    FeatureRecognitionJobListResponse,
    FeatureRecognitionJobResponse,
    FeatureRecognitionOptions,
    FeatureRecognitionReportResponse,
)
from ..schemas.mesh import MeshOutputMetadataResponse
from .feature_detectors import (
    CircularAndHoleDetector,
    CylindricalFeatureDetector,
    MechanicalFeatureDetector,
    PlanarFeatureDetector,
    SphericalFeatureDetector,
    build_cad_readiness_report,
    build_mesh_analysis_context,
    classify_object_geometry,
    compute_plane_relationships,
    compute_surface_characteristics,
    detect_symmetry_and_repetition,
    segment_remaining_surfaces,
)
from .mesh_service import get_mesh_output_metadata
from .project_service import require_existing_project
from .storage_service import (
    FeatureJobPaths,
    atomic_write_json,
    ensure_feature_job_directories,
    ensure_within_base,
    get_feature_job_paths,
    get_mesh_job_paths,
    read_json_file,
)

logger = logging.getLogger(__name__)

ACTIVE_FEATURE_STATUSES = frozenset({"queued", "processing"})

_LOCK_GUARD = threading.Lock()
_FEATURE_LOCKS: dict[str, threading.Lock] = {}


def _get_project_lock(project_id: UUID) -> threading.Lock:
    key = str(project_id)
    with _LOCK_GUARD:
        lock = _FEATURE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _FEATURE_LOCKS[key] = lock
        return lock


def analyze_mesh_features(
    project_id: UUID,
    job_id: UUID,
    mesh_job_id: UUID,
    mesh_path: Path,
    source_mesh_relative_path: str,
    job_paths: FeatureJobPaths,
    options: FeatureRecognitionOptions,
    mesh_meta: MeshOutputMetadataResponse | None = None,
    reconstruction_job_ids: list[UUID] | None = None,
) -> tuple[FeatureRecognitionReportResponse, dict]:
    """Run modular geometric feature recognition and segmentation read-only on a mesh."""
    ctx = build_mesh_analysis_context(mesh_path=mesh_path, options=options)

    for detector in (
        PlanarFeatureDetector(),
        CylindricalFeatureDetector(),
        SphericalFeatureDetector(),
        CircularAndHoleDetector(),
        MechanicalFeatureDetector(),
    ):
        detector.detect(ctx)

    segment_remaining_surfaces(ctx)

    # Record explicit geometry origin (reconstructed vs inferred vs unknown) without overwriting evidence_classification
    for feat in ctx.features:
        if feat.evidence_classification == "unknown":
            feat.geometry_origin = "unknown"
        elif feat.evidence_classification == "inferred":
            feat.geometry_origin = "inferred"
        else:
            feat.geometry_origin = "reconstructed"

    plane_relationships = compute_plane_relationships(ctx.features)
    surface_summary = compute_surface_characteristics(ctx)
    symmetry_findings = detect_symmetry_and_repetition(ctx)
    cad_readiness = build_cad_readiness_report(ctx, surface_summary)
    geometry_classification = classify_object_geometry(ctx, surface_summary, cad_readiness)

    mesh_quality_warnings: list[str] = []
    if not surface_summary.is_watertight:
        mesh_quality_warnings.append(
            f"Source mesh is not watertight ({surface_summary.boundary_loop_count} boundary loop(s)); enclosed volume and boolean assumptions are limited."
        )
    if mesh_meta is not None:
        mesh_quality_warnings.extend(mesh_meta.geometry_profile.warnings)
        if mesh_meta.geometry_provenance.smoothing_applied:
            mesh_quality_warnings.append("Source mesh had smoothing applied during Step 8 optimization.")
        if mesh_meta.geometry_provenance.decimation_applied:
            mesh_quality_warnings.append("Source mesh had decimation applied during Step 8 optimization.")
        if mesh_meta.quality_report.deviation_from_input.rms_distance > max(ctx.diagonal * 0.02, 1e-4):
            mesh_quality_warnings.append(
                f"Elevated Step 8 reconstruction deviation (RMS={mesh_meta.quality_report.deviation_from_input.rms_distance:.6f})."
            )
    # Deduplicate warnings preserving order
    mesh_quality_warnings = list(dict.fromkeys(mesh_quality_warnings))

    provenance = FeatureProvenance(
        project_id=project_id,
        mesh_job_id=mesh_job_id,
        source_mesh_variant=options.source_mesh_variant,
        source_mesh_relative_path=source_mesh_relative_path,
        mesh_algorithm=mesh_meta.algorithm if mesh_meta else "unknown",
        source_pointcloud_job_id=mesh_meta.source_pointcloud_job_id if mesh_meta else None,
        source_filename=mesh_meta.source_filename if mesh_meta else None,
        reconstruction_job_ids=reconstruction_job_ids or [],
        mesh_provenance_notes=mesh_meta.geometry_provenance.notes if mesh_meta else [],
    )
    coord_info = CoordinateSystemInfo(
        units=options.units,
        units_note=(
            "Units are unknown; dimensional values reflect raw uncalibrated source mesh coordinates."
            if options.units == "unknown"
            else f"Coordinates reported in caller-specified '{options.units}' without rescaling."
        ),
    )

    segmentation_payload = {
        "job_id": str(job_id),
        "project_id": str(project_id),
        "mesh_job_id": str(mesh_job_id),
        "total_faces": int(len(ctx.faces)),
        "face_region_ids": ctx.face_region_ids,
        "regions": [r.model_dump(mode="json") for r in ctx.regions],
    }

    report = FeatureRecognitionReportResponse(
        job_id=job_id,
        project_id=project_id,
        mesh_job_id=mesh_job_id,
        source_mesh_variant=options.source_mesh_variant,
        source_mesh_relative_path=source_mesh_relative_path,
        units=options.units,
        coordinate_system_preserved=True,
        coordinate_system=coord_info,
        source_mesh_modified=False,
        geometry_classification=geometry_classification,
        bounding_box=ctx.bounding_box,
        options=options,
        resolved_thresholds={
            "plane_distance_threshold": round(ctx.plane_dist_threshold, 6),
            "cylinder_distance_threshold": round(ctx.cylinder_dist_threshold, 6),
            "median_edge_length": round(ctx.median_edge_length, 6),
            "diagonal": round(ctx.diagonal, 6),
        },
        processing_metadata={
            "detectors_executed": [
                "PlanarFeatureDetector",
                "CylindricalFeatureDetector",
                "SphericalFeatureDetector",
                "CircularAndHoleDetector",
                "MechanicalFeatureDetector",
            ],
            "segmentation_enabled": True,
            "symmetry_enabled": options.detect_symmetry,
        },
        provenance=provenance,
        mesh_quality_warnings=mesh_quality_warnings,
        surface_characteristics=surface_summary,
        features=ctx.features,
        plane_relationships=plane_relationships,
        regions=ctx.regions,
        symmetry_findings=symmetry_findings,
        cad_readiness=cad_readiness,
        segmentation_relative_path=job_paths.segmentation_relative_path,
    )
    return report, segmentation_payload


def _to_job_response(record: dict) -> FeatureRecognitionJobResponse:
    return FeatureRecognitionJobResponse(
        job_id=UUID(record["job_id"]),
        project_id=UUID(record["project_id"]),
        mesh_job_id=UUID(record["mesh_job_id"]),
        status=record["status"],
        stage=record["stage"],
        source_mesh_variant=record["source_mesh_variant"],
        units=record.get("units", "unknown"),
        created_at=datetime.fromisoformat(record["created_at"]),
        started_at=(
            datetime.fromisoformat(record["started_at"]) if record.get("started_at") else None
        ),
        completed_at=(
            datetime.fromisoformat(record["completed_at"]) if record.get("completed_at") else None
        ),
        options=FeatureRecognitionOptions(**record["options"]),
        feature_count=record.get("feature_count", 0),
        region_count=record.get("region_count", 0),
        geometry_classification=record.get("geometry_classification"),
        overall_cad_readiness=record.get("overall_cad_readiness"),
        confidence_score=record.get("confidence_score"),
        workspace_relative_path=record["workspace_relative_path"],
        report_relative_path=record.get("report_relative_path"),
        segmentation_relative_path=record.get("segmentation_relative_path"),
        error_message=record.get("error_message"),
    )


def _update_feature_record(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    **updates: object,
) -> None:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.features_meta_file, [])
        if not isinstance(records, list):
            records = []
        for record in records:
            if record.get("job_id") == str(job_id):
                record.update(updates)
                break
        atomic_write_json(project_paths.features_meta_file, records)


def create_feature_job(
    settings: Settings,
    project_id: UUID,
    mesh_job_id: UUID,
    options: FeatureRecognitionOptions,
) -> tuple[FeatureRecognitionJobResponse, Path, str]:
    """Validate project and completed Step 8 mesh job, then queue feature recognition."""
    project_paths = require_existing_project(settings, project_id)
    mesh_meta = get_mesh_output_metadata(settings, project_id, mesh_job_id)
    mesh_paths = get_mesh_job_paths(settings, project_id, mesh_job_id)

    if options.source_mesh_variant == "raw":
        source_mesh_path = ensure_within_base(mesh_paths.raw_mesh_ply_file, mesh_paths.output_dir)
        source_mesh_rel = mesh_meta.raw_mesh_relative_path
    else:
        source_mesh_path = ensure_within_base(
            mesh_paths.optimized_mesh_ply_file, mesh_paths.output_dir
        )
        source_mesh_rel = mesh_meta.optimized_mesh_relative_path

    if not source_mesh_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Source mesh '{options.source_mesh_variant}' file was not found.",
        )

    job_id = uuid4()
    job_paths = get_feature_job_paths(settings, project_id, job_id)
    ensure_feature_job_directories(job_paths)

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "job_id": str(job_id),
        "project_id": str(project_id),
        "mesh_job_id": str(mesh_job_id),
        "status": "queued",
        "stage": "queued",
        "source_mesh_variant": options.source_mesh_variant,
        "units": options.units,
        "created_at": now_iso,
        "started_at": None,
        "completed_at": None,
        "options": options.model_dump(),
        "feature_count": 0,
        "region_count": 0,
        "geometry_classification": None,
        "overall_cad_readiness": None,
        "confidence_score": None,
        "workspace_relative_path": job_paths.workspace_relative_path,
        "report_relative_path": None,
        "segmentation_relative_path": None,
        "error_message": None,
    }

    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.features_meta_file, [])
        if not isinstance(records, list):
            records = []
        records.append(record)
        atomic_write_json(project_paths.features_meta_file, records)

    return _to_job_response(record), source_mesh_path, source_mesh_rel


def run_feature_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    mesh_job_id: UUID,
    source_mesh_path: Path,
    source_mesh_rel: str,
    options: FeatureRecognitionOptions,
) -> None:
    """Execute geometric feature recognition in background and persist reports atomically."""
    try:
        job_paths = get_feature_job_paths(settings, project_id, job_id)
        ensure_feature_job_directories(job_paths)

        _update_feature_record(
            settings,
            project_id,
            job_id,
            status="processing",
            stage="processing",
            started_at=datetime.now(timezone.utc).isoformat(),
        )

        project_paths = require_existing_project(settings, project_id)
        mesh_meta: MeshOutputMetadataResponse | None = None
        try:
            mesh_meta = get_mesh_output_metadata(settings, project_id, mesh_job_id)
        except Exception:
            mesh_meta = None

        recon_records = read_json_file(project_paths.reconstructions_meta_file, [])
        recon_ids: list[UUID] = []
        if isinstance(recon_records, list):
            for rec in recon_records:
                if rec.get("status") == "completed" and rec.get("job_id"):
                    try:
                        recon_ids.append(UUID(rec["job_id"]))
                    except ValueError:
                        pass

        report, segmentation_payload = analyze_mesh_features(
            project_id=project_id,
            job_id=job_id,
            mesh_job_id=mesh_job_id,
            mesh_path=source_mesh_path,
            source_mesh_relative_path=source_mesh_rel,
            job_paths=job_paths,
            options=options,
            mesh_meta=mesh_meta,
            reconstruction_job_ids=recon_ids,
        )

        atomic_write_json(job_paths.segmentation_file, segmentation_payload)
        atomic_write_json(job_paths.report_file, report.model_dump(mode="json"))

        _update_feature_record(
            settings,
            project_id,
            job_id,
            status="completed",
            stage="completed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            feature_count=len(report.features),
            region_count=len(report.regions),
            geometry_classification=report.geometry_classification,
            overall_cad_readiness=report.cad_readiness.overall_readiness,
            confidence_score=report.cad_readiness.confidence_score,
            report_relative_path=job_paths.report_relative_path,
            segmentation_relative_path=job_paths.segmentation_relative_path,
            error_message=None,
        )
    except Exception as exc:
        logger.exception("Feature recognition job %s failed for project %s", job_id, project_id)
        _update_feature_record(
            settings,
            project_id,
            job_id,
            status="failed",
            stage="failed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            error_message=str(exc) or "Feature recognition failed.",
        )


def list_feature_jobs(settings: Settings, project_id: UUID) -> FeatureRecognitionJobListResponse:
    """List all feature recognition jobs for a project sorted newest first."""
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.features_meta_file, [])
    if not isinstance(records, list):
        records = []

    jobs = [_to_job_response(record) for record in records]
    jobs.sort(key=lambda item: item.created_at, reverse=True)
    return FeatureRecognitionJobListResponse(project_id=project_id, total=len(jobs), jobs=jobs)


def _find_feature_record(settings: Settings, project_id: UUID, job_id: UUID) -> dict:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.features_meta_file, [])
    if not isinstance(records, list):
        records = []

    for record in records:
        if record.get("job_id") == str(job_id) and record.get("project_id") == str(project_id):
            return record

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Feature recognition job '{job_id}' was not found in project '{project_id}'.",
    )


def get_feature_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> FeatureRecognitionJobResponse:
    """Retrieve status and summary metrics for a feature recognition job."""
    record = _find_feature_record(settings, project_id, job_id)
    return _to_job_response(record)


def get_feature_report(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> FeatureRecognitionReportResponse:
    """Retrieve complete feature recognition and CAD-readiness report for a completed job."""
    record = _find_feature_record(settings, project_id, job_id)
    job_status = record.get("status")

    if job_status in ACTIVE_FEATURE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Feature recognition job '{job_id}' is not finished yet "
                f"(current status: '{job_status}')."
            ),
        )

    if job_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Feature recognition job '{job_id}' failed: "
                f"{record.get('error_message') or 'Unknown error.'}"
            ),
        )

    job_paths = get_feature_job_paths(settings, project_id, job_id)
    report_data = read_json_file(job_paths.report_file, None)
    if not isinstance(report_data, dict):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Feature recognition report for job '{job_id}' was not found.",
        )
    return FeatureRecognitionReportResponse(**report_data)
