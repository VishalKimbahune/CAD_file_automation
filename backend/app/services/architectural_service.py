"""Indoor room reconstruction analysis: floor, ceiling, walls, openings, and fixture clusters."""

from datetime import datetime, timezone
import math
from pathlib import Path
from uuid import UUID

import numpy as np
import open3d as o3d

from .storage_service import ensure_within_base, atomic_write_json


def _orthonormal_basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = axis / max(float(np.linalg.norm(axis)), 1e-12)
    ref = np.array([1.0, 0.0, 0.0], dtype=np.float64) if abs(n[0]) < 0.85 else np.array([0.0, 1.0, 0.0], dtype=np.float64)
    u = np.cross(n, ref)
    u /= max(float(np.linalg.norm(u)), 1e-12)
    v = np.cross(n, u)
    v /= max(float(np.linalg.norm(v)), 1e-12)
    return u, v, n


def _estimate_up_vector(points: np.ndarray) -> np.ndarray:
    """Estimate vertical up axis conservatively using Open3D normals or COLMAP Y-down heuristic."""
    if len(points) < 20:
        return np.array([0.0, -1.0, 0.0], dtype=np.float64)

    # COLMAP typically aligns camera Y downward -> world up is approximately -Y.
    pcd = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(points))
    aabb = pcd.get_axis_aligned_bounding_box()
    diag = max(float(np.linalg.norm(aabb.get_extent())), 1e-4)
    dist_thresh = max(diag * 0.015, 1e-3)

    best_up = np.array([0.0, -1.0, 0.0], dtype=np.float64)
    best_horizontal_score = -1.0
    for candidate_up in (
        np.array([0.0, -1.0, 0.0], dtype=np.float64),
        np.array([0.0, 0.0, 1.0], dtype=np.float64),
        np.array([0.0, 1.0, 0.0], dtype=np.float64),
    ):
        # Test plane alignment against up direction via RANSAC on lowest 40% points
        proj = points @ candidate_up
        low_mask = proj <= np.quantile(proj, 0.45)
        low_pts = points[low_mask]
        if len(low_pts) < 15:
            continue
        low_pcd = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(low_pts))
        model, inliers = low_pcd.segment_plane(
            distance_threshold=dist_thresh,
            ransac_n=3,
            num_iterations=200,
        )
        if len(inliers) > best_horizontal_score:
            plane_n = np.asarray(model[:3], dtype=np.float64)
            plane_n /= max(float(np.linalg.norm(plane_n)), 1e-12)
            if abs(float(np.dot(plane_n, candidate_up))) >= 0.85:
                best_horizontal_score = float(len(inliers))
                best_up = plane_n if float(np.dot(plane_n, candidate_up)) > 0 else -plane_n

    return best_up


def _detect_wall_openings(u_coords: np.ndarray, h_coords: np.ndarray, wall_height: float) -> list[dict]:
    """Detect conservative inferred door/window void pockets inside a wall's 2D projection."""
    if len(u_coords) < 35 or wall_height <= 1e-4:
        return []

    u_min, u_max = float(np.min(u_coords)), float(np.max(u_coords))
    h_min, h_max = float(np.min(h_coords)), float(np.max(h_coords))
    u_span = u_max - u_min
    h_span = h_max - h_min
    if u_span <= 1e-4 or h_span <= 1e-4:
        return []

    nu, nh = 16, 10
    grid, _, _ = np.histogram2d(
        u_coords,
        h_coords,
        bins=[nu, nh],
        range=[[u_min, u_max], [h_min, h_max]],
    )

    openings: list[dict] = []
    # Find contiguous empty columns (cells surrounded on left/right by occupied wall columns)
    col_occ = np.sum(grid > 0, axis=1)
    for ui in range(2, nu - 2):
        if col_occ[ui] <= 1 and col_occ[ui - 1] >= 2 and col_occ[ui + 1] >= 2:
            empty_rows = np.where(grid[ui] == 0)[0]
            if len(empty_rows) >= 3:
                low_frac = float(empty_rows[0]) / float(nh)
                high_frac = float(empty_rows[-1] + 1) / float(nh)
                kind = "door_candidate" if low_frac <= 0.2 else "window_candidate"
                openings.append(
                    {
                        "opening_type": kind,
                        "evidence_classification": "inferred",
                        "center_u_fraction": round((ui + 0.5) / nu, 3),
                        "height_band_fraction": [round(low_frac, 3), round(high_frac, 3)],
                        "confidence": 0.42,
                        "note": "Inferred from localized point-cloud void bounded by wall points; verify against occlusion.",
                    }
                )
    return openings[:4]


def analyze_indoor_room_geometry(
    project_id: UUID,
    reconstruction_job_id: UUID,
    points_xyz: np.ndarray,
    data_basis: str,
    scale_calibrated: bool,
    output_dir: Path,
) -> dict:
    """Extract architectural room primitives (floor, ceiling, walls, openings, fixtures)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = ensure_within_base(output_dir / "architectural_report.json", output_dir)

    if len(points_xyz) < 30:
        report = {
            "project_id": str(project_id),
            "reconstruction_job_id": str(reconstruction_job_id),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "scene_type": "indoor_room",
            "data_basis": data_basis,
            "scale_calibrated": scale_calibrated,
            "units": "unknown",
            "room_bounds": None,
            "floor": None,
            "ceiling": None,
            "walls": [],
            "openings": [],
            "furniture_or_fixture_clusters": [],
            "warnings": [
                f"Insufficient 3D points ({len(points_xyz)}) for architectural room extraction."
            ],
        }
        atomic_write_json(report_path, report)
        return report

    up = _estimate_up_vector(points_xyz)
    u_axis, v_axis, n_up = _orthonormal_basis(up)

    # Rotate into Z-up architectural working coordinates (non-destructive)
    basis_mat = np.column_stack([u_axis, v_axis, n_up])
    pts_arch = points_xyz @ basis_mat

    pcd = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(pts_arch))
    aabb = pcd.get_axis_aligned_bounding_box()
    extent = np.asarray(aabb.get_extent(), dtype=np.float64)
    diag = max(float(np.linalg.norm(extent)), 1e-4)
    plane_dist = max(diag * 0.015, 1e-3)

    remaining_indices = np.arange(len(pts_arch))
    floor_info = None
    ceiling_info = None
    walls: list[dict] = []
    openings: list[dict] = []

    z_all = pts_arch[:, 2]
    z_min, z_max = float(np.min(z_all)), float(np.max(z_all))
    z_span = max(z_max - z_min, 1e-4)

    # Iterative plane extraction separating horizontal slabs from vertical walls
    search_pool = remaining_indices.copy()
    consumed_global_mask = np.zeros(len(pts_arch), dtype=bool)
    for _ in range(12):
        if len(search_pool) < 25:
            break
        sub_pcd = pcd.select_by_index(search_pool.tolist())
        model, inliers = sub_pcd.segment_plane(
            distance_threshold=plane_dist,
            ransac_n=3,
            num_iterations=350,
        )
        if len(inliers) < max(15, int(len(pts_arch) * 0.025)):
            break

        plane_normal = np.asarray(model[:3], dtype=np.float64)
        plane_normal /= max(float(np.linalg.norm(plane_normal)), 1e-12)
        inlier_global = search_pool[np.asarray(inliers, dtype=int)]
        inlier_pts = pts_arch[inlier_global]
        centroid = np.mean(inlier_pts, axis=0)
        inlier_z = float(centroid[2])

        up_alignment = abs(float(plane_normal[2]))  # Z-up in pts_arch
        consumed_as_architecture = False
        if up_alignment >= 0.85:
            # Horizontal candidate: floor (bottom band) vs ceiling (top band) only; keep interior tabletops for fixture clustering
            rel_z = (inlier_z - z_min) / z_span
            xy_ext = np.max(inlier_pts[:, :2], axis=0) - np.min(inlier_pts[:, :2], axis=0)
            horiz_span = float(max(xy_ext[0], xy_ext[1]))
            if rel_z <= 0.22 and floor_info is None and horiz_span >= diag * 0.25:
                floor_info = {
                    "evidence_classification": "measured",
                    "elevation_z": round(inlier_z, 4),
                    "extent_uv": [round(float(xy_ext[0]), 4), round(float(xy_ext[1]), 4)],
                    "supporting_points": int(len(inlier_global)),
                }
                consumed_as_architecture = True
            elif rel_z >= 0.78 and ceiling_info is None and horiz_span >= diag * 0.25:
                ceiling_info = {
                    "evidence_classification": "measured",
                    "elevation_z": round(inlier_z, 4),
                    "extent_uv": [round(float(xy_ext[0]), 4), round(float(xy_ext[1]), 4)],
                    "supporting_points": int(len(inlier_global)),
                }
                consumed_as_architecture = True
        elif up_alignment <= 0.38:
            # Vertical wall candidate (require architectural span rather than small furniture faces)
            horiz_n = np.array([plane_normal[0], plane_normal[1], 0.0], dtype=np.float64)
            horiz_n /= max(float(np.linalg.norm(horiz_n)), 1e-12)
            tangent = np.array([-horiz_n[1], horiz_n[0], 0.0], dtype=np.float64)
            u_proj = inlier_pts @ tangent
            h_proj = inlier_pts[:, 2]
            wall_len = float(np.max(u_proj) - np.min(u_proj))
            wall_h = float(np.max(h_proj) - np.min(h_proj))

            if wall_len >= diag * 0.20 and wall_h >= z_span * 0.25:
                wall_id = f"wall_{len(walls) + 1}"
                wall_openings = _detect_wall_openings(u_proj, h_proj, wall_h)
                for op in wall_openings:
                    op["wall_id"] = wall_id
                    openings.append(op)
                walls.append(
                    {
                        "wall_id": wall_id,
                        "evidence_classification": "measured",
                        "normal_xy": [round(float(horiz_n[0]), 4), round(float(horiz_n[1]), 4)],
                        "center": [round(float(c), 4) for c in centroid],
                        "length": round(wall_len, 4),
                        "height": round(wall_h, 4),
                        "supporting_points": int(len(inlier_global)),
                    }
                )
                consumed_as_architecture = True

        # Always advance search_pool past found plane so loop keeps checking other architectural planes,
        # while only marking truly architectural floor/ceiling/wall points as consumed against fixtures.
        keep_mask = np.ones(len(search_pool), dtype=bool)
        keep_mask[np.asarray(inliers, dtype=int)] = False
        search_pool = search_pool[keep_mask]
        if consumed_as_architecture:
            consumed_global_mask[inlier_global] = True

    remaining_indices = remaining_indices[~consumed_global_mask]

    # Cluster remaining interior points into furniture/fixture candidates
    fixtures: list[dict] = []
    if len(remaining_indices) >= 25:
        rem_pcd = pcd.select_by_index(remaining_indices.tolist())
        labels = np.asarray(
            rem_pcd.cluster_dbscan(eps=max(diag * 0.04, 1e-3), min_points=12, print_progress=False)
        )
        rem_pts = np.asarray(rem_pcd.points)
        unique_labels = [int(lbl) for lbl in np.unique(labels) if lbl >= 0]
        for idx, lbl in enumerate(unique_labels[:12], start=1):
            c_pts = rem_pts[labels == lbl]
            c_min = np.min(c_pts, axis=0)
            c_max = np.max(c_pts, axis=0)
            c_ext = c_max - c_min
            c_cen = (c_min + c_max) * 0.5
            fixtures.append(
                {
                    "cluster_id": f"fixture_{idx}",
                    "classification": "furniture_or_fixture_candidate",
                    "evidence_classification": "measured" if len(c_pts) >= 40 else "inferred",
                    "center": [round(float(v), 4) for v in c_cen],
                    "extent": [round(float(v), 4) for v in c_ext],
                    "point_count": int(len(c_pts)),
                }
            )

    warnings: list[str] = []
    if not scale_calibrated:
        warnings.append(
            "Room dimensions and elevations are in uncalibrated relative SfM units (unknown scale)."
        )
    if data_basis.startswith("sparse"):
        warnings.append(
            "Geometry was recovered from sparse camera tie-points because dense GPU/OpenMVS MVS is inactive; wall/floor openings are low-confidence estimates."
        )
    if floor_info is None:
        warnings.append("No dominant floor slab plane was cleanly isolated; height bounds use overall Z extent.")
    if len(walls) < 2:
        warnings.append(
            f"Only {len(walls)} wall plane(s) extracted; capture continuous overlapping sweeps across corners for closed room geometry."
        )

    est_height = (
        round(ceiling_info["elevation_z"] - floor_info["elevation_z"], 4)
        if floor_info is not None and ceiling_info is not None
        else round(z_span, 4)
    )

    report = {
        "project_id": str(project_id),
        "reconstruction_job_id": str(reconstruction_job_id),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scene_type": "indoor_room",
        "data_basis": data_basis,
        "scale_calibrated": scale_calibrated,
        "units": "unknown" if not scale_calibrated else "meter",
        "room_bounds": {
            "extent_x": round(float(extent[0]), 4),
            "extent_y": round(float(extent[1]), 4),
            "extent_z_height": est_height,
            "total_points_analyzed": int(len(pts_arch)),
        },
        "floor": floor_info,
        "ceiling": ceiling_info,
        "walls": walls,
        "openings": openings,
        "furniture_or_fixture_clusters": fixtures,
        "warnings": warnings,
    }
    atomic_write_json(report_path, report)
    return report
