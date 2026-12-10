"""General-purpose mesh reconstruction, optimization, quality validation, and CAD routing."""

from collections import defaultdict, deque
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import tempfile
import threading
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
import numpy as np
import open3d as o3d
from scipy.spatial import cKDTree
import trimesh

from ..core.config import Settings
from ..schemas.mesh import (
    GeometryProfile,
    GeometryProvenance,
    MeshDeviationMetrics,
    MeshJobListResponse,
    MeshJobResponse,
    MeshOutputMetadataResponse,
    MeshQualityReport,
    MeshReconstructionOptions,
    RecommendedCadStrategy,
)
from ..schemas.pointcloud import BoundingBoxStats, PointCloudFormat
from .mesh_engines import get_mesh_engine
from .pointcloud_service import (
    SUPPORTED_POINTCLOUD_EXTENSIONS,
    _stream_pointcloud_upload,
    get_pointcloud_output_metadata,
)
from .project_service import require_existing_project
from .storage_service import (
    MeshJobPaths,
    atomic_write_json,
    ensure_mesh_job_directories,
    ensure_within_base,
    get_mesh_job_paths,
    get_pointcloud_job_paths,
    read_json_file,
)
from .upload_service import sanitize_original_filename

logger = logging.getLogger(__name__)

ACTIVE_MESH_STATUSES = frozenset({"queued", "processing"})

_LOCK_GUARD = threading.Lock()
_MESH_LOCKS: dict[str, threading.Lock] = {}


class MeshReconstructionError(RuntimeError):
    """Raised when mesh reconstruction, optimization, or validation fails."""


def _get_project_lock(project_id: UUID) -> threading.Lock:
    key = str(project_id)
    with _LOCK_GUARD:
        lock = _MESH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _MESH_LOCKS[key] = lock
        return lock


def _compute_median_nn_spacing(points: np.ndarray) -> float:
    """Estimate characteristic point spacing deterministically via KD-tree nearest neighbors."""
    if len(points) < 2:
        return 0.01
    sample = points if len(points) <= 10000 else points[np.linspace(0, len(points) - 1, 10000, dtype=int)]
    tree = cKDTree(sample)
    dists, _ = tree.query(sample, k=2)
    nn_dists = dists[:, 1]
    positive = nn_dists[nn_dists > 0.0]
    if len(positive) == 0:
        return 0.01
    return float(np.median(positive))


def _mesh_bounding_box(mesh: o3d.geometry.TriangleMesh) -> BoundingBoxStats:
    """Compute axis-aligned bounding box stats without altering coordinates."""
    aabb = mesh.get_axis_aligned_bounding_box()
    return BoundingBoxStats(
        min_bound=[float(v) for v in aabb.get_min_bound()],
        max_bound=[float(v) for v in aabb.get_max_bound()],
        extent=[float(v) for v in aabb.get_extent()],
        center=[float(v) for v in aabb.get_center()],
    )


def _count_boundary_edges_and_loops(tm: trimesh.Trimesh) -> tuple[int, int]:
    """Count boundary edges and connected boundary loops using pure NumPy/BFS."""
    if len(tm.faces) == 0:
        return 0, 0

    unique_edges, counts = np.unique(tm.edges_sorted, axis=0, return_counts=True)
    boundary_edges = unique_edges[counts == 1]
    edge_count = int(len(boundary_edges))
    if edge_count == 0:
        return 0, 0

    adjacency: dict[int, list[int]] = defaultdict(list)
    for u, v in boundary_edges:
        ui, vi = int(u), int(v)
        adjacency[ui].append(vi)
        adjacency[vi].append(ui)

    visited: set[int] = set()
    loops = 0
    for start in adjacency:
        if start in visited:
            continue
        loops += 1
        queue = deque([start])
        visited.add(start)
        while queue:
            curr = queue.popleft()
            for nxt in adjacency[curr]:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)

    return edge_count, loops


def _compute_point_to_mesh_deviation(
    points: np.ndarray,
    mesh: o3d.geometry.TriangleMesh,
) -> MeshDeviationMetrics:
    """Measure unsigned Euclidean distance from input points to reconstructed triangles."""
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(mesh))
    query_tensor = o3d.core.Tensor(points.astype(np.float32), dtype=o3d.core.Dtype.Float32)
    distances = scene.compute_distance(query_tensor).numpy()

    return MeshDeviationMetrics(
        measured_point_count=int(len(distances)),
        mean_distance=float(np.mean(distances)),
        rms_distance=float(np.sqrt(np.mean(np.square(distances)))),
        percentile_95_distance=float(np.percentile(distances, 95.0)),
        max_distance=float(np.max(distances)),
    )


def _optimize_mesh(
    raw_mesh: o3d.geometry.TriangleMesh,
    options: MeshReconstructionOptions,
) -> tuple[o3d.geometry.TriangleMesh, bool, bool, int]:
    """Clean and optionally optimize mesh while preserving sharp features and real holes."""
    mesh = o3d.geometry.TriangleMesh(raw_mesh)
    mesh.remove_duplicated_vertices()
    mesh.remove_duplicated_triangles()
    mesh.remove_degenerate_triangles()
    mesh.remove_unreferenced_vertices()

    if not mesh.is_edge_manifold(allow_boundary_edges=True):
        mesh.remove_non_manifold_edges()
        mesh.remove_unreferenced_vertices()

    removed_components = 0
    if options.remove_isolated_small_components and len(mesh.triangles) > 0:
        triangle_clusters, cluster_n_triangles, _ = mesh.cluster_connected_triangles()
        if len(cluster_n_triangles) > 1:
            cluster_counts = np.asarray(cluster_n_triangles)
            max_count = int(cluster_counts.max())
            min_keep = max(10, int(max_count * options.min_component_triangle_ratio))
            clusters_arr = np.asarray(triangle_clusters)
            remove_mask = cluster_counts[clusters_arr] < min_keep
            if np.any(remove_mask) and not np.all(remove_mask):
                removed_components = int(np.sum(cluster_counts < min_keep))
                mesh.remove_triangles_by_mask(remove_mask)
                mesh.remove_unreferenced_vertices()

    smoothing_applied = False
    if options.taubin_smooth_iterations > 0 and len(mesh.triangles) > 0:
        mesh = mesh.filter_smooth_taubin(number_of_iterations=options.taubin_smooth_iterations)
        smoothing_applied = True

    decimation_applied = False
    if (
        options.decimation_target_triangles is not None
        and len(mesh.triangles) > options.decimation_target_triangles
    ):
        mesh = mesh.simplify_quadric_decimation(
            target_number_of_triangles=options.decimation_target_triangles,
            boundary_weight=1.0,
        )
        mesh.remove_degenerate_triangles()
        mesh.remove_unreferenced_vertices()
        decimation_applied = True

    if len(mesh.triangles) == 0 or len(mesh.vertices) == 0:
        raise MeshReconstructionError("Mesh optimization produced an empty mesh.")

    mesh.compute_vertex_normals()
    mesh.compute_triangle_normals()
    return mesh, smoothing_applied, decimation_applied, removed_components


def _analyze_quality_and_profile(
    input_points: np.ndarray,
    opt_mesh: o3d.geometry.TriangleMesh,
    extrapolated_gap_filling: bool,
) -> tuple[MeshQualityReport, GeometryProfile]:
    """Validate mesh topology, compute deviation, and classify downstream CAD strategy."""
    vertices = np.asarray(opt_mesh.vertices)
    triangles = np.asarray(opt_mesh.triangles)
    tm = trimesh.Trimesh(vertices=vertices, faces=triangles, process=False)

    is_edge_manifold = bool(opt_mesh.is_edge_manifold(allow_boundary_edges=True))
    is_vertex_manifold = bool(opt_mesh.is_vertex_manifold())
    is_winding_consistent = bool(tm.is_winding_consistent)
    is_watertight = bool(tm.is_watertight and opt_mesh.is_watertight())
    boundary_edges, boundary_loops = _count_boundary_edges_and_loops(tm)

    _, cluster_n_triangles, _ = opt_mesh.cluster_connected_triangles()
    connected_components = int(len(cluster_n_triangles))
    bbox = _mesh_bounding_box(opt_mesh)
    deviation = _compute_point_to_mesh_deviation(input_points, opt_mesh)

    quality_report = MeshQualityReport(
        vertex_count=int(len(vertices)),
        triangle_count=int(len(triangles)),
        is_watertight=is_watertight,
        is_winding_consistent=is_winding_consistent,
        is_edge_manifold=is_edge_manifold,
        is_vertex_manifold=is_vertex_manifold,
        euler_number=int(tm.euler_number),
        connected_components=connected_components,
        boundary_edge_count=boundary_edges,
        boundary_loop_count=boundary_loops,
        surface_area=float(max(tm.area, 0.0)),
        volume=float(abs(tm.volume)) if is_watertight else None,
        bounding_box=bbox,
        deviation_from_input=deviation,
    )

    angles_rad = tm.face_adjacency_angles
    if len(angles_rad) > 0:
        angles_deg = np.degrees(angles_rad)
        sharp_edge_ratio = float(np.mean(angles_deg >= 35.0))
        planar_or_orthogonal_ratio = float(
            np.mean((angles_deg <= 5.0) | ((angles_deg >= 85.0) & (angles_deg <= 95.0)))
        )
        smooth_curved_ratio = float(np.mean((angles_deg > 5.0) & (angles_deg < 35.0)))
    else:
        sharp_edge_ratio = 0.0
        planar_or_orthogonal_ratio = 0.0
        smooth_curved_ratio = 0.0

    diag = float(np.linalg.norm(np.asarray(bbox.extent, dtype=np.float64)))
    rel_rms = deviation.rms_distance / max(diag, 1e-6)

    warnings: list[str] = []
    confidence = 1.0
    if rel_rms > 0.01:
        penalty = min(0.45, (rel_rms - 0.01) * 10.0)
        confidence -= penalty
    if not is_watertight:
        confidence -= 0.15
        warnings.append(
            f"Mesh is not watertight ({boundary_loops} open boundary loop(s)); enclosed volume is unavailable."
        )
    if not is_edge_manifold or not is_vertex_manifold:
        confidence -= 0.2
        warnings.append("Mesh contains non-manifold edges or vertices; CAD B-Rep conversion may fail.")
    if connected_components > 1:
        confidence -= 0.05
        warnings.append(
            f"Mesh has {connected_components} disconnected components; verify whether multi-part or incomplete scan."
        )
    if extrapolated_gap_filling and not is_watertight:
        warnings.append(
            "Poisson reconstruction extrapolated across sparse regions and was trimmed; inspect boundaries carefully."
        )
    if len(angles_rad) == 0:
        confidence = min(confidence, 0.2)
        warnings.append("Too few adjacent triangles for reliable geometric surface classification.")

    confidence = round(max(0.0, min(1.0, confidence)), 4)

    if (
        len(angles_rad) == 0
        or confidence < 0.4
        or rel_rms > 0.05
        or (not is_watertight and boundary_loops > 10)
    ):
        strategy: RecommendedCadStrategy = "mesh_fallback_only"
        warnings.append(
            "Geometric quality or completeness is below threshold for reliable parametric CAD; retain mesh fallback."
        )
    elif sharp_edge_ratio >= 0.02 and smooth_curved_ratio >= 0.20:
        strategy = "hybrid_parametric_freeform"
    elif planar_or_orthogonal_ratio >= 0.65 and sharp_edge_ratio >= 0.02:
        strategy = "parametric_primitives"
    else:
        strategy = "freeform_nurbs"

    parametric_candidate = round(
        min(1.0, planar_or_orthogonal_ratio + (0.5 * sharp_edge_ratio)), 4
    )
    freeform_candidate = round(max(0.0, min(1.0, smooth_curved_ratio)), 4)
    supports_hybrid = strategy == "hybrid_parametric_freeform" or (
        parametric_candidate >= 0.2 and freeform_candidate >= 0.2
    )

    profile = GeometryProfile(
        sharp_edge_ratio=round(sharp_edge_ratio, 4),
        planar_or_orthogonal_ratio=round(planar_or_orthogonal_ratio, 4),
        smooth_curved_ratio=round(smooth_curved_ratio, 4),
        supports_hybrid_decomposition=supports_hybrid,
        parametric_candidate_ratio=parametric_candidate,
        freeform_candidate_ratio=freeform_candidate,
        recommended_cad_strategy=strategy,
        confidence_score=confidence,
        warnings=warnings,
    )
    return quality_report, profile


def _write_mesh_ply_atomically(mesh: o3d.geometry.TriangleMesh, target_path: Path) -> int:
    """Write an Open3D TriangleMesh as PLY atomically without distorting coordinates."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=target_path.parent,
            prefix=f".{target_path.stem}_",
            suffix=".ply",
            delete=False,
        ) as tmp_handle:
            tmp_path = Path(tmp_handle.name)

        ok = o3d.io.write_triangle_mesh(str(tmp_path), mesh)
        if not ok or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
            raise MeshReconstructionError(f"Failed writing mesh file '{target_path.name}'.")
        os.replace(tmp_path, target_path)
        return int(target_path.stat().st_size)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _write_preview_glb_atomically(mesh: o3d.geometry.TriangleMesh, target_path: Path) -> int:
    """Export mesh preview as GLB via Trimesh atomically."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tm = trimesh.Trimesh(
        vertices=np.asarray(mesh.vertices),
        faces=np.asarray(mesh.triangles),
        process=False,
    )
    glb_bytes = tm.export(file_type="glb")
    if not isinstance(glb_bytes, (bytes, bytearray)) or len(glb_bytes) == 0:
        raise MeshReconstructionError("Failed exporting GLB preview.")

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target_path.parent,
            prefix=".preview_",
            suffix=".glb",
            delete=False,
        ) as tmp_handle:
            tmp_path = Path(tmp_handle.name)
            tmp_handle.write(glb_bytes)
        os.replace(tmp_path, target_path)
        return int(target_path.stat().st_size)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def reconstruct_and_optimize_mesh(
    input_path: Path,
    input_format: PointCloudFormat,
    measured_source: str,
    job_paths: MeshJobPaths,
    options: MeshReconstructionOptions,
) -> dict:
    """Run surface reconstruction, sharp-feature-preserving cleanup, and quality validation."""
    try:
        pcd = o3d.io.read_point_cloud(str(input_path), format=input_format)
    except Exception as exc:
        raise MeshReconstructionError(
            f"Open3D failed to read input '{input_format}' point cloud."
        ) from exc

    if pcd is None or pcd.is_empty():
        raise MeshReconstructionError("Input point cloud contains zero points.")

    pcd = pcd.remove_non_finite_points(remove_nan=True, remove_infinite=True)
    if len(pcd.points) < 4:
        raise MeshReconstructionError(
            "Input point cloud must contain at least 4 finite points for mesh reconstruction."
        )

    input_points = np.asarray(pcd.points, dtype=np.float64)
    median_spacing = _compute_median_nn_spacing(input_points)

    engine = get_mesh_engine(options.algorithm)
    raw_mesh, algo_params_used = engine.reconstruct(pcd, options, median_spacing)
    if len(raw_mesh.vertices) == 0 or len(raw_mesh.triangles) == 0:
        raise MeshReconstructionError(
            f"Mesh engine '{options.algorithm}' produced zero triangles."
        )

    raw_mesh.compute_vertex_normals()
    raw_bbox = _mesh_bounding_box(raw_mesh)
    raw_file_size = _write_mesh_ply_atomically(raw_mesh, job_paths.raw_mesh_ply_file)

    opt_mesh, smoothing_applied, decimation_applied, removed_components = _optimize_mesh(
        raw_mesh, options
    )
    opt_file_size = _write_mesh_ply_atomically(opt_mesh, job_paths.optimized_mesh_ply_file)

    preview_size: int | None = None
    if options.export_preview_glb:
        preview_size = _write_preview_glb_atomically(opt_mesh, job_paths.preview_glb_file)

    quality_report, geometry_profile = _analyze_quality_and_profile(
        input_points=input_points,
        opt_mesh=opt_mesh,
        extrapolated_gap_filling=engine.extrapolates_gaps,
    )

    provenance_notes: list[str] = [
        "Original raw mesher output preserved separately in raw_mesh.ply without scaling."
    ]
    if engine.extrapolates_gaps:
        provenance_notes.append(
            "Screened Poisson can extrapolate across sparse gaps; low-density regions were trimmed when configured."
        )
    else:
        provenance_notes.append(
            f"Interpolatory '{options.algorithm}' triangulation connects measured points without gap extrapolation."
        )
    if removed_components > 0:
        provenance_notes.append(
            f"Removed {removed_components} tiny disconnected speckle component(s) below triangle ratio threshold."
        )
    if smoothing_applied:
        provenance_notes.append(
            f"Taubin smoothing ({options.taubin_smooth_iterations} iterations) modified vertex positions."
        )
    if decimation_applied:
        provenance_notes.append(
            f"Quadric decimation reduced triangle count toward {options.decimation_target_triangles}."
        )

    provenance = GeometryProvenance(
        measured_source=measured_source,
        reconstructed_surface=options.algorithm,
        extrapolated_gap_filling=engine.extrapolates_gaps,
        hole_filling_applied=False,
        smoothing_applied=smoothing_applied,
        decimation_applied=decimation_applied,
        scale_modified=False,
        notes=provenance_notes,
    )

    return {
        "algorithm_parameters_used": {
            "median_nn_spacing": round(median_spacing, 8),
            **algo_params_used,
        },
        "raw_mesh_vertex_count": int(len(raw_mesh.vertices)),
        "raw_mesh_triangle_count": int(len(raw_mesh.triangles)),
        "raw_mesh_bounding_box": raw_bbox.model_dump(),
        "raw_mesh_file_size": raw_file_size,
        "optimized_mesh_file_size": opt_file_size,
        "preview_glb_file_size": preview_size,
        "quality_report": quality_report.model_dump(),
        "geometry_profile": geometry_profile.model_dump(),
        "geometry_provenance": provenance.model_dump(),
    }


def _to_job_response(record: dict) -> MeshJobResponse:
    return MeshJobResponse(
        job_id=UUID(record["job_id"]),
        project_id=UUID(record["project_id"]),
        status=record["status"],
        stage=record["stage"],
        algorithm=record["algorithm"],
        source_pointcloud_job_id=(
            UUID(record["source_pointcloud_job_id"])
            if record.get("source_pointcloud_job_id")
            else None
        ),
        source_filename=record["source_filename"],
        source_format=record["source_format"],
        created_at=datetime.fromisoformat(record["created_at"]),
        started_at=(
            datetime.fromisoformat(record["started_at"]) if record.get("started_at") else None
        ),
        completed_at=(
            datetime.fromisoformat(record["completed_at"]) if record.get("completed_at") else None
        ),
        parameters=MeshReconstructionOptions(**record["parameters"]),
        algorithm_parameters_used=record.get("algorithm_parameters_used", {}),
        raw_mesh_vertex_count=record.get("raw_mesh_vertex_count"),
        raw_mesh_triangle_count=record.get("raw_mesh_triangle_count"),
        raw_mesh_bounding_box=(
            BoundingBoxStats(**record["raw_mesh_bounding_box"])
            if record.get("raw_mesh_bounding_box")
            else None
        ),
        quality_report=(
            MeshQualityReport(**record["quality_report"])
            if record.get("quality_report")
            else None
        ),
        geometry_profile=(
            GeometryProfile(**record["geometry_profile"])
            if record.get("geometry_profile")
            else None
        ),
        geometry_provenance=(
            GeometryProvenance(**record["geometry_provenance"])
            if record.get("geometry_provenance")
            else None
        ),
        workspace_relative_path=record["workspace_relative_path"],
        raw_mesh_relative_path=record.get("raw_mesh_relative_path"),
        optimized_mesh_relative_path=record.get("optimized_mesh_relative_path"),
        preview_glb_relative_path=record.get("preview_glb_relative_path"),
        error_message=record.get("error_message"),
    )


def _update_mesh_record(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    **updates: object,
) -> None:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.meshes_meta_file, [])
        if not isinstance(records, list):
            records = []
        for record in records:
            if record.get("job_id") == str(job_id):
                record.update(updates)
                break
        atomic_write_json(project_paths.meshes_meta_file, records)


async def create_mesh_job(
    settings: Settings,
    project_id: UUID,
    options: MeshReconstructionOptions,
    source_pointcloud_job_id: UUID | None = None,
    upload_file: UploadFile | None = None,
) -> tuple[MeshJobResponse, Path, PointCloudFormat, str]:
    """Validate point-cloud input source (Step 7 job or uploaded file) and queue mesh job."""
    project_paths = require_existing_project(settings, project_id)

    has_source_job = source_pointcloud_job_id is not None
    has_upload = upload_file is not None
    if has_source_job == has_upload:
        if upload_file is not None:
            await upload_file.close()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide exactly one input source: either 'source_pointcloud_job_id' or 'file'.",
        )

    get_mesh_engine(options.algorithm)

    job_id = uuid4()
    job_paths = get_mesh_job_paths(settings, project_id, job_id)
    ensure_mesh_job_directories(job_paths)

    if source_pointcloud_job_id is not None:
        pcd_meta = get_pointcloud_output_metadata(settings, project_id, source_pointcloud_job_id)
        pcd_paths = get_pointcloud_job_paths(settings, project_id, source_pointcloud_job_id)
        input_path = ensure_within_base(pcd_paths.output_ply_file, pcd_paths.output_dir)
        input_format: PointCloudFormat = "ply"
        source_filename = pcd_meta.output_filename
        measured_source = f"pointcloud_job:{source_pointcloud_job_id}"
    else:
        assert upload_file is not None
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
        input_path, _ = await _stream_pointcloud_upload(
            upload_file=upload_file,
            dest_dir=job_paths.input_dir,
            ext=ext,
            fmt=fmt,
            max_file_size=settings.max_mesh_input_pointcloud_size_bytes,
            chunk_size=settings.upload_chunk_size_bytes,
        )
        input_format = fmt
        source_filename = safe_original
        measured_source = f"uploaded_point_cloud:{safe_original}"

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "job_id": str(job_id),
        "project_id": str(project_id),
        "status": "queued",
        "stage": "queued",
        "algorithm": options.algorithm,
        "source_pointcloud_job_id": str(source_pointcloud_job_id) if source_pointcloud_job_id else None,
        "source_filename": source_filename,
        "source_format": input_format,
        "measured_source": measured_source,
        "created_at": now_iso,
        "started_at": None,
        "completed_at": None,
        "parameters": options.model_dump(),
        "algorithm_parameters_used": {},
        "raw_mesh_vertex_count": None,
        "raw_mesh_triangle_count": None,
        "raw_mesh_bounding_box": None,
        "raw_mesh_file_size": None,
        "optimized_mesh_file_size": None,
        "preview_glb_file_size": None,
        "quality_report": None,
        "geometry_profile": None,
        "geometry_provenance": None,
        "workspace_relative_path": job_paths.workspace_relative_path,
        "raw_mesh_relative_path": None,
        "optimized_mesh_relative_path": None,
        "preview_glb_relative_path": None,
        "error_message": None,
    }

    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.meshes_meta_file, [])
        if not isinstance(records, list):
            records = []
        records.append(record)
        atomic_write_json(project_paths.meshes_meta_file, records)

    return _to_job_response(record), input_path, input_format, measured_source


def run_mesh_job(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    input_path: Path,
    input_format: PointCloudFormat,
    measured_source: str,
    options: MeshReconstructionOptions,
) -> None:
    """Execute mesh reconstruction, optimization, and quality reporting in the background."""
    try:
        job_paths = get_mesh_job_paths(settings, project_id, job_id)
        ensure_mesh_job_directories(job_paths)

        _update_mesh_record(
            settings,
            project_id,
            job_id,
            status="processing",
            stage="processing",
            started_at=datetime.now(timezone.utc).isoformat(),
        )

        result = reconstruct_and_optimize_mesh(
            input_path=input_path,
            input_format=input_format,
            measured_source=measured_source,
            job_paths=job_paths,
            options=options,
        )

        _update_mesh_record(
            settings,
            project_id,
            job_id,
            status="completed",
            stage="completed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            algorithm_parameters_used=result["algorithm_parameters_used"],
            raw_mesh_vertex_count=result["raw_mesh_vertex_count"],
            raw_mesh_triangle_count=result["raw_mesh_triangle_count"],
            raw_mesh_bounding_box=result["raw_mesh_bounding_box"],
            raw_mesh_file_size=result["raw_mesh_file_size"],
            optimized_mesh_file_size=result["optimized_mesh_file_size"],
            preview_glb_file_size=result["preview_glb_file_size"],
            quality_report=result["quality_report"],
            geometry_profile=result["geometry_profile"],
            geometry_provenance=result["geometry_provenance"],
            raw_mesh_relative_path=job_paths.raw_mesh_relative_path,
            optimized_mesh_relative_path=job_paths.optimized_mesh_relative_path,
            preview_glb_relative_path=(
                job_paths.preview_glb_relative_path
                if result["preview_glb_file_size"] is not None
                else None
            ),
            error_message=None,
        )
    except Exception as exc:
        logger.exception("Mesh reconstruction job %s failed for project %s", job_id, project_id)
        _update_mesh_record(
            settings,
            project_id,
            job_id,
            status="failed",
            stage="failed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            error_message=str(exc) or "Mesh reconstruction failed.",
        )


def create_and_run_mesh_from_pointcloud_job(
    settings: Settings,
    project_id: UUID,
    source_pointcloud_job_id: UUID,
    options: MeshReconstructionOptions,
) -> MeshJobResponse:
    """Create, execute synchronously, and persist a Step 8 mesh job chained from a Step 7 job."""
    project_paths = require_existing_project(settings, project_id)
    pcd_meta = get_pointcloud_output_metadata(settings, project_id, source_pointcloud_job_id)
    pcd_paths = get_pointcloud_job_paths(settings, project_id, source_pointcloud_job_id)
    input_path = ensure_within_base(pcd_paths.output_ply_file, pcd_paths.output_dir)
    measured_source = f"pointcloud_job:{source_pointcloud_job_id}"

    job_id = uuid4()
    job_paths = get_mesh_job_paths(settings, project_id, job_id)
    ensure_mesh_job_directories(job_paths)

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "job_id": str(job_id),
        "project_id": str(project_id),
        "status": "queued",
        "stage": "queued",
        "algorithm": options.algorithm,
        "source_pointcloud_job_id": str(source_pointcloud_job_id),
        "source_filename": pcd_meta.output_filename,
        "source_format": "ply",
        "measured_source": measured_source,
        "created_at": now_iso,
        "started_at": None,
        "completed_at": None,
        "parameters": options.model_dump(),
        "algorithm_parameters_used": {},
        "raw_mesh_vertex_count": None,
        "raw_mesh_triangle_count": None,
        "raw_mesh_bounding_box": None,
        "raw_mesh_file_size": None,
        "optimized_mesh_file_size": None,
        "preview_glb_file_size": None,
        "quality_report": None,
        "geometry_profile": None,
        "geometry_provenance": None,
        "workspace_relative_path": job_paths.workspace_relative_path,
        "raw_mesh_relative_path": None,
        "optimized_mesh_relative_path": None,
        "preview_glb_relative_path": None,
        "error_message": None,
    }
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.meshes_meta_file, [])
        if not isinstance(records, list):
            records = []
        records.append(record)
        atomic_write_json(project_paths.meshes_meta_file, records)

    run_mesh_job(
        settings=settings,
        project_id=project_id,
        job_id=job_id,
        input_path=input_path,
        input_format="ply",
        measured_source=measured_source,
        options=options,
    )
    return get_mesh_job(settings=settings, project_id=project_id, job_id=job_id)


def list_mesh_jobs(settings: Settings, project_id: UUID) -> MeshJobListResponse:
    """List all mesh reconstruction jobs for a project sorted newest first."""
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.meshes_meta_file, [])
    if not isinstance(records, list):
        records = []

    jobs = [_to_job_response(record) for record in records]
    jobs.sort(key=lambda item: item.created_at, reverse=True)
    return MeshJobListResponse(project_id=project_id, total=len(jobs), jobs=jobs)


def _find_mesh_record(settings: Settings, project_id: UUID, job_id: UUID) -> dict:
    project_paths = require_existing_project(settings, project_id)
    lock = _get_project_lock(project_id)
    with lock:
        records = read_json_file(project_paths.meshes_meta_file, [])
    if not isinstance(records, list):
        records = []

    for record in records:
        if record.get("job_id") == str(job_id) and record.get("project_id") == str(project_id):
            return record

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Mesh job '{job_id}' was not found in project '{project_id}'.",
    )


def get_mesh_job(settings: Settings, project_id: UUID, job_id: UUID) -> MeshJobResponse:
    """Retrieve status, quality metrics, and strategy profile for a mesh job."""
    record = _find_mesh_record(settings, project_id, job_id)
    return _to_job_response(record)


def get_mesh_output_metadata(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> MeshOutputMetadataResponse:
    """Retrieve validated output metadata for a completed mesh reconstruction job."""
    record = _find_mesh_record(settings, project_id, job_id)
    job_status = record.get("status")

    if job_status in ACTIVE_MESH_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Mesh job '{job_id}' is not finished yet (current status: '{job_status}').",
        )

    if job_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Mesh job '{job_id}' failed: {record.get('error_message') or 'Unknown error.'}",
        )

    job_paths = get_mesh_job_paths(settings, project_id, job_id)
    if not job_paths.raw_mesh_ply_file.is_file() or not job_paths.optimized_mesh_ply_file.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Output mesh files for job '{job_id}' were not found.",
        )

    preview_rel = (
        job_paths.preview_glb_relative_path if job_paths.preview_glb_file.is_file() else None
    )
    preview_size = (
        int(job_paths.preview_glb_file.stat().st_size) if preview_rel is not None else None
    )

    return MeshOutputMetadataResponse(
        job_id=job_id,
        project_id=project_id,
        algorithm=record["algorithm"],
        source_pointcloud_job_id=(
            UUID(record["source_pointcloud_job_id"])
            if record.get("source_pointcloud_job_id")
            else None
        ),
        source_filename=record["source_filename"],
        raw_mesh_relative_path=job_paths.raw_mesh_relative_path,
        raw_mesh_file_size=int(job_paths.raw_mesh_ply_file.stat().st_size),
        optimized_mesh_relative_path=job_paths.optimized_mesh_relative_path,
        optimized_mesh_file_size=int(job_paths.optimized_mesh_ply_file.stat().st_size),
        preview_glb_relative_path=preview_rel,
        preview_glb_file_size=preview_size,
        algorithm_parameters_used=record.get("algorithm_parameters_used", {}),
        raw_mesh_bounding_box=BoundingBoxStats(**record["raw_mesh_bounding_box"]),
        quality_report=MeshQualityReport(**record["quality_report"]),
        geometry_profile=GeometryProfile(**record["geometry_profile"]),
        geometry_provenance=GeometryProvenance(**record["geometry_provenance"]),
        parameters=MeshReconstructionOptions(**record["parameters"]),
    )


def get_mesh_output_file(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
    variant: Literal["optimized", "raw", "glb", "stl"] = "optimized",
) -> tuple[Path, str, str]:
    """Resolve and validate a completed mesh job's PLY, GLB, or optional STL artifact path."""
    get_mesh_output_metadata(settings=settings, project_id=project_id, job_id=job_id)
    job_paths = get_mesh_job_paths(settings, project_id, job_id)

    if variant == "optimized":
        target = ensure_within_base(job_paths.optimized_mesh_ply_file, job_paths.output_dir)
        media_type = "application/octet-stream"
        filename = f"{job_id}_optimized.ply"
    elif variant == "raw":
        target = ensure_within_base(job_paths.raw_mesh_ply_file, job_paths.output_dir)
        media_type = "application/octet-stream"
        filename = f"{job_id}_raw.ply"
    elif variant == "glb":
        target = ensure_within_base(job_paths.preview_glb_file, job_paths.output_dir)
        media_type = "model/gltf-binary"
        filename = f"{job_id}_preview.glb"
    elif variant == "stl":
        cand_opt = ensure_within_base(job_paths.output_dir / "optimized_mesh.stl", job_paths.output_dir)
        cand_prev = ensure_within_base(job_paths.output_dir / "preview.stl", job_paths.output_dir)
        target = cand_opt if cand_opt.is_file() else cand_prev
        media_type = "model/stl"
        filename = f"{job_id}_mesh.stl"
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported mesh variant '{variant}'.",
        )

    if not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mesh artifact variant '{variant}' is not available for job '{job_id}'.",
        )

    return target, media_type, filename
