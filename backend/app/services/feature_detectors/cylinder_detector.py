"""RANSAC cylindrical feature detection via normal cross-products and 2D circle fitting."""

import math
from uuid import uuid4

import numpy as np

from ...schemas.features import DetectedFeature
from .base import (
    FeatureDetector,
    MeshAnalysisContext,
    connected_face_components,
    orthonormal_basis_from_normal,
)


def _fit_circle_2d_kasa(pts_2d: np.ndarray, weights: np.ndarray) -> tuple[float, float, float] | None:
    """Weighted algebraic least-squares 2D circle fit returning (cu, cv, radius)."""
    if len(pts_2d) < 3:
        return None
    w = np.maximum(weights, 1e-12)
    sw = np.sqrt(w)[:, None]
    u = pts_2d[:, 0]
    v = pts_2d[:, 1]
    A = np.column_stack([u, v, np.ones(len(pts_2d), dtype=np.float64)]) * sw
    b = -(u * u + v * v) * sw[:, 0]
    try:
        sol, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    cu = -0.5 * float(sol[0])
    cv = -0.5 * float(sol[1])
    r_sq = cu * cu + cv * cv - float(sol[2])
    if not math.isfinite(r_sq) or r_sq <= 1e-10:
        return None
    return cu, cv, math.sqrt(r_sq)


class CylindricalFeatureDetector(FeatureDetector):
    """Detect exterior shafts/bosses and interior cylindrical bores via RANSAC."""

    detector_name = "cylinder_normal_ransac"

    def detect(self, ctx: MeshAnalysisContext) -> None:
        dist_thresh = ctx.cylinder_dist_threshold
        min_area = ctx.total_area * ctx.options.min_region_area_ratio
        sin_axis_tol = math.sin(math.radians(18.0))
        cos_radial_tol = math.cos(math.radians(24.0))
        rng = np.random.default_rng(108)

        detected_count = 0

        for _ in range(ctx.options.max_cylinders * 3):
            if detected_count >= ctx.options.max_cylinders:
                break

            pool = ctx.unassigned_face_indices()
            pool = pool[ctx.face_areas[pool] > 1e-12]
            if len(pool) < 6:
                break
            if float(np.sum(ctx.face_areas[pool])) < min_area:
                break

            pool_areas = ctx.face_areas[pool]
            probs = pool_areas / float(np.sum(pool_areas))
            pool_centroids = ctx.face_centroids[pool]
            pool_normals = ctx.face_normals[pool]

            best_inliers: np.ndarray | None = None
            best_area = 0.0
            best_axis = np.array([0.0, 0.0, 1.0])
            best_center_3d = np.zeros(3)
            best_radius = 0.0

            n_trials = min(80, len(pool) * 2)
            idx_a = rng.choice(pool, size=n_trials, replace=True, p=probs)
            idx_b = rng.choice(pool, size=n_trials, replace=True, p=probs)

            for fa, fb in zip(idx_a, idx_b, strict=True):
                if fa == fb:
                    continue
                na = ctx.face_normals[int(fa)]
                nb = ctx.face_normals[int(fb)]
                cross = np.cross(na, nb)
                cross_norm = float(np.linalg.norm(cross))
                # Normals must differ enough to define a stable cylinder axis
                if cross_norm < 0.25:
                    continue
                axis = cross / cross_norm

                # Keep faces whose normals are roughly orthogonal to axis
                axis_dots = np.abs(pool_normals @ axis)
                perp_mask = axis_dots <= sin_axis_tol
                if int(np.sum(perp_mask)) < 6:
                    continue

                u, v, axis = orthonormal_basis_from_normal(axis)
                cand_pts = pool_centroids[perp_mask]
                cand_normals = pool_normals[perp_mask]
                cand_areas = pool_areas[perp_mask]
                cand_pool_idx = pool[perp_mask]

                pts_2d = np.column_stack([cand_pts @ u, cand_pts @ v])
                # Estimate initial circle from local pairs around seed fa
                pa = ctx.face_centroids[int(fa)]
                pb = ctx.face_centroids[int(fb)]
                # Project normals to 2D plane and intersect lines along normals
                pa_2d = np.array([float(pa @ u), float(pa @ v)])
                pb_2d = np.array([float(pb @ u), float(pb @ v)])
                na_2d = np.array([float(na @ u), float(na @ v)])
                nb_2d = np.array([float(nb @ u), float(nb @ v)])
                det = na_2d[0] * (-nb_2d[1]) - na_2d[1] * (-nb_2d[0])
                if abs(det) < 1e-6:
                    continue
                rhs = pb_2d - pa_2d
                t = (rhs[0] * (-nb_2d[1]) - rhs[1] * (-nb_2d[0])) / det
                c2d = pa_2d + t * na_2d
                r0 = float(np.linalg.norm(pa_2d - c2d))
                if r0 <= dist_thresh or r0 > ctx.diagonal * 3.0:
                    continue

                radii_to_c = np.linalg.norm(pts_2d - c2d, axis=1)
                radial_dirs = (pts_2d - c2d) / np.maximum(radii_to_c[:, None], 1e-12)
                normals_2d = np.column_stack([cand_normals @ u, cand_normals @ v])
                normals_2d /= np.maximum(np.linalg.norm(normals_2d, axis=1, keepdims=True), 1e-12)
                radial_align = np.abs(np.sum(radial_dirs * normals_2d, axis=1))

                inlier_sub = (np.abs(radii_to_c - r0) <= dist_thresh) & (
                    radial_align >= cos_radial_tol
                )
                inlier_faces = cand_pool_idx[inlier_sub]
                if len(inlier_faces) < 6:
                    continue

                area_sum = float(np.sum(ctx.face_areas[inlier_faces]))
                if area_sum > best_area:
                    best_area = area_sum
                    best_inliers = inlier_faces
                    best_axis = axis
                    best_center_3d = c2d[0] * u + c2d[1] * v
                    best_radius = r0

            if best_inliers is None or best_area < min_area:
                break

            # Split into connected mesh patches so stepped coaxial shaft sections stay separate
            components = connected_face_components(best_inliers, ctx.face_adjacency_map)
            components.sort(key=lambda c: float(np.sum(ctx.face_areas[c])), reverse=True)

            claimed_any = False
            for comp in components:
                if detected_count >= ctx.options.max_cylinders:
                    break
                comp_area = float(np.sum(ctx.face_areas[comp]))
                if comp_area < min_area or len(comp) < 6:
                    continue

                u, v, axis = orthonormal_basis_from_normal(best_axis)
                comp_centroids = ctx.face_centroids[comp]
                comp_areas = ctx.face_areas[comp]
                comp_pts_2d = np.column_stack([comp_centroids @ u, comp_centroids @ v])
                fitted = _fit_circle_2d_kasa(comp_pts_2d, comp_areas)
                if fitted is None:
                    continue
                cu, cv, radius = fitted
                if radius <= dist_thresh or radius > ctx.diagonal * 3.0:
                    continue

                # Evaluate radial residuals over component vertices
                comp_verts = np.unique(ctx.faces[comp].ravel())
                vert_pts = ctx.vertices[comp_verts]
                vert_2d = np.column_stack([vert_pts @ u, vert_pts @ v])
                center_2d = np.array([cu, cv], dtype=np.float64)
                radial_errs = np.abs(np.linalg.norm(vert_2d - center_2d, axis=1) - radius)
                rms_err = float(np.sqrt(np.mean(np.square(radial_errs))))
                max_err = float(np.max(radial_errs))

                if rms_err > dist_thresh * 1.5 or (rms_err / radius) > 0.04:
                    continue

                # True cylindrical faces have normals strictly perpendicular to the cylinder axis
                rms_axial_normal = float(
                    np.sqrt(np.mean(np.square(ctx.face_normals[comp] @ axis)))
                )
                if rms_axial_normal > 0.16:
                    continue

                # Check angular arc coverage around cylinder axis
                angles = np.arctan2(comp_pts_2d[:, 1] - cv, comp_pts_2d[:, 0] - cu)
                sorted_ang = np.sort(angles)
                gaps = np.diff(np.concatenate([sorted_ang, [sorted_ang[0] + 2.0 * math.pi]]))
                max_gap_deg = float(math.degrees(np.max(gaps)))
                arc_coverage_deg = round(max(0.0, 360.0 - max_gap_deg), 2)
                if arc_coverage_deg < 120.0:
                    continue

                # Axial extent along cylinder axis
                axial_coords = vert_pts @ axis
                axial_min = float(np.min(axial_coords))
                axial_max = float(np.max(axial_coords))
                cyl_length = axial_max - axial_min
                if cyl_length <= dist_thresh:
                    continue
                mid_axial = 0.5 * (axial_min + axial_max)
                center_3d = cu * u + cv * v + mid_axial * axis

                # Distinguish convex exterior shaft/boss from concave interior cylindrical bore
                radial_3d = comp_centroids - (
                    cu * u + cv * v + (comp_centroids @ axis)[:, None] * axis[None, :]
                )
                radial_3d /= np.maximum(np.linalg.norm(radial_3d, axis=1, keepdims=True), 1e-12)
                signed_radial_dot = float(np.mean(np.sum(radial_3d * ctx.face_normals[comp], axis=1)))
                is_concave = signed_radial_dot < 0.0

                err_score = max(0.0, 1.0 - (rms_err / max(dist_thresh * 2.0, 1e-6)))
                cov_score = min(1.0, arc_coverage_deg / 270.0)
                confidence = round(max(0.1, min(0.99, 0.60 * err_score + 0.40 * cov_score)), 4)

                warnings: list[str] = []
                if arc_coverage_deg < 180.0:
                    evidence = "inferred"
                    warnings.append(
                        f"Partial cylindrical arc ({arc_coverage_deg:.1f} deg); full cylinder geometry is inferred."
                    )
                elif confidence < 0.6:
                    evidence = "inferred"
                    warnings.append("Elevated cylindrical fitting residual; verify surface smoothness.")
                else:
                    evidence = "measured"

                region_id = ctx.next_region_id()
                claimed = ctx.claim_faces(comp, region_id)
                if len(claimed) == 0:
                    continue

                feature_id = uuid4()
                region = ctx.build_region_segment(
                    region_id=region_id,
                    face_indices=claimed,
                    region_kind="cylindrical",
                    evidence_classification=evidence,
                    assigned_feature_id=feature_id,
                    uncertain=(evidence != "measured"),
                    notes=warnings,
                )
                ctx.regions.append(region)

                feature = DetectedFeature(
                    feature_id=feature_id,
                    feature_type="cylinder",
                    evidence_classification=evidence,
                    units=ctx.options.units,
                    position=[float(x) for x in center_3d],
                    orientation=[float(x) for x in axis],
                    dimensions={
                        "radius": round(radius, 6),
                        "diameter": round(2.0 * radius, 6),
                        "length": round(cyl_length, 6),
                        "area": round(comp_area, 6),
                    },
                    parameters={
                        "axis": [float(x) for x in axis],
                        "center": [float(x) for x in center_3d],
                        "radius": round(radius, 6),
                        "length": round(cyl_length, 6),
                        "is_concave": is_concave,
                        "arc_coverage_degrees": arc_coverage_deg,
                    },
                    detection_method=self.detector_name,
                    fitting_error=round(rms_err, 6),
                    max_error=round(max_err, 6),
                    confidence_score=confidence,
                    region_id=region_id,
                    supporting_face_count=int(len(claimed)),
                    supporting_vertex_count=int(len(comp_verts)),
                    warnings=warnings,
                )
                ctx.features.append(feature)
                detected_count += 1
                claimed_any = True

            if not claimed_any:
                break
