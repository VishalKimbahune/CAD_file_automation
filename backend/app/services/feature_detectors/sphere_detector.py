"""RANSAC spherical primitive detector via weighted algebraic sphere fitting."""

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


def _fit_sphere_algebraic(
    pts: np.ndarray,
    weights: np.ndarray,
) -> tuple[np.ndarray, float] | None:
    """Weighted linear least-squares 3D sphere fit returning (center, radius)."""
    if len(pts) < 4:
        return None
    w = np.maximum(weights, 1e-12)
    sw = np.sqrt(w)[:, None]
    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    A = np.column_stack([2.0 * x, 2.0 * y, 2.0 * z, np.ones(len(pts), dtype=np.float64)]) * sw
    b = (x * x + y * y + z * z) * sw[:, 0]
    try:
        sol, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
    except np.linalg.LinAlgError:
        return None
    center = np.array([float(sol[0]), float(sol[1]), float(sol[2])], dtype=np.float64)
    r_sq = float(np.dot(center, center) + float(sol[3]))
    if not math.isfinite(r_sq) or r_sq <= 1e-10:
        return None
    return center, math.sqrt(r_sq)


class SphericalFeatureDetector(FeatureDetector):
    """Detect convex or concave spherical surfaces without forcing freeform blobs into spheres."""

    detector_name = "sphere_normal_ransac"

    def detect(self, ctx: MeshAnalysisContext) -> None:
        dist_thresh = ctx.cylinder_dist_threshold
        min_area = max(ctx.total_area * ctx.options.min_region_area_ratio, ctx.total_area * 0.05)
        cos_radial_tol = math.cos(math.radians(20.0))
        rng = np.random.default_rng(209)

        detected_count = 0
        for _ in range(12):
            if detected_count >= 8:
                break

            pool = ctx.unassigned_face_indices()
            pool = pool[ctx.face_areas[pool] > 1e-12]
            if len(pool) < 12:
                break
            if float(np.sum(ctx.face_areas[pool])) < min_area:
                break

            pool_areas = ctx.face_areas[pool]
            probs = pool_areas / float(np.sum(pool_areas))
            pool_centroids = ctx.face_centroids[pool]
            pool_normals = ctx.face_normals[pool]

            best_inliers: np.ndarray | None = None
            best_area = 0.0

            n_trials = min(60, len(pool))
            # Pick a weighted seed triangle pair whose normals point roughly toward/away from a sphere center
            seeds = rng.choice(pool, size=n_trials, replace=True, p=probs)
            peers = rng.choice(pool, size=n_trials, replace=True, p=probs)

            for fa, fb in zip(seeds, peers, strict=True):
                if fa == fb:
                    continue
                pa = ctx.face_centroids[int(fa)]
                pb = ctx.face_centroids[int(fb)]
                na = ctx.face_normals[int(fa)]
                nb = ctx.face_normals[int(fb)]

                # Two normals on a sphere must not be collinear
                if abs(float(np.dot(na, nb))) > math.cos(math.radians(15.0)):
                    continue

                # Closest point between ray pa + t*na and ray pb + s*nb
                d = pa - pb
                b_dot = float(np.dot(na, nb))
                denom = 1.0 - b_dot * b_dot
                if denom < 1e-6:
                    continue
                da = float(np.dot(na, d))
                db = float(np.dot(nb, d))
                ta = (b_dot * db - da) / denom
                tb = (db - b_dot * da) / denom
                c_a = pa + ta * na
                c_b = pb + tb * nb
                if float(np.linalg.norm(c_a - c_b)) > dist_thresh * 3.0:
                    continue

                cand_center = 0.5 * (c_a + c_b)
                r0 = 0.5 * (float(np.linalg.norm(pa - cand_center)) + float(np.linalg.norm(pb - cand_center)))
                if r0 <= dist_thresh * 2.0 or r0 > ctx.diagonal * 3.0:
                    continue

                vecs = pool_centroids - cand_center
                dists = np.linalg.norm(vecs, axis=1)
                radial_dirs = vecs / np.maximum(dists[:, None], 1e-12)
                radial_align = np.abs(np.sum(radial_dirs * pool_normals, axis=1))
                inlier_mask = (np.abs(dists - r0) <= dist_thresh) & (radial_align >= cos_radial_tol)
                inlier_faces = pool[inlier_mask]
                if len(inlier_faces) < 12:
                    continue

                area_sum = float(np.sum(ctx.face_areas[inlier_faces]))
                if area_sum > best_area:
                    best_area = area_sum
                    best_inliers = inlier_faces

            if best_inliers is None or best_area < min_area:
                break

            components = connected_face_components(best_inliers, ctx.face_adjacency_map)
            components.sort(key=lambda c: float(np.sum(ctx.face_areas[c])), reverse=True)

            claimed_any = False
            for comp in components:
                comp_area = float(np.sum(ctx.face_areas[comp]))
                if len(comp) < 12 or comp_area < min_area:
                    continue

                fitted = _fit_sphere_algebraic(ctx.face_centroids[comp], ctx.face_areas[comp])
                if fitted is None:
                    continue
                center, radius = fitted
                if radius <= dist_thresh * 2.0 or radius > ctx.diagonal * 3.0:
                    continue

                comp_verts = np.unique(ctx.faces[comp].ravel())
                vert_pts = ctx.vertices[comp_verts]
                vert_vecs = vert_pts - center
                vert_radii = np.linalg.norm(vert_vecs, axis=1)
                radial_errs = np.abs(vert_radii - radius)
                rms_err = float(np.sqrt(np.mean(np.square(radial_errs))))
                max_err = float(np.max(radial_errs))

                # Reject non-spherical organic undulations
                if rms_err > dist_thresh * 1.5 or (rms_err / radius) > 0.03:
                    continue

                face_vecs = ctx.face_centroids[comp] - center
                face_norms = np.linalg.norm(face_vecs, axis=1, keepdims=True)
                radial_dirs = face_vecs / np.maximum(face_norms, 1e-12)
                signed_dot = np.sum(radial_dirs * ctx.face_normals[comp], axis=1)
                mean_abs_align = float(np.mean(np.abs(signed_dot)))
                if mean_abs_align < cos_radial_tol:
                    continue
                is_concave = float(np.mean(signed_dot)) < 0.0

                # Estimate angular coverage relative to sphere's total area 4*pi*r^2
                expected_sphere_area = 4.0 * math.pi * radius * radius
                area_coverage = min(1.0, comp_area / max(expected_sphere_area, 1e-12))
                if area_coverage < 0.15:
                    continue

                err_score = max(0.0, 1.0 - (rms_err / max(dist_thresh * 2.0, 1e-6)))
                cov_score = min(1.0, area_coverage / 0.65)
                confidence = round(max(0.1, min(0.99, 0.65 * err_score + 0.35 * cov_score)), 4)

                warnings: list[str] = []
                if area_coverage < 0.45:
                    evidence = "inferred"
                    warnings.append(
                        f"Partial spherical patch ({area_coverage * 100:.1f}% surface coverage); full sphere geometry is inferred."
                    )
                elif confidence < 0.6:
                    evidence = "inferred"
                    warnings.append("Elevated spherical fitting residual; verify surface regularity.")
                else:
                    evidence = "measured"

                region_id = ctx.next_region_id()
                claimed = ctx.claim_faces(comp, region_id)
                if len(claimed) == 0:
                    continue

                avg_normal = np.mean(ctx.face_normals[claimed] * ctx.face_areas[claimed, None], axis=0)
                _, _, dom_dir = orthonormal_basis_from_normal(avg_normal)

                notes = [
                    "Spherical surface primitive detected; labeled curved for downstream hybrid/NURBS/primitive routing."
                ] + warnings

                feature_id = uuid4()
                # Preserve region_kind='curved' so mixed/freeform coverage rules remain consistent.
                region = ctx.build_region_segment(
                    region_id=region_id,
                    face_indices=claimed,
                    region_kind="curved",
                    evidence_classification=evidence,
                    assigned_feature_id=feature_id,
                    uncertain=(evidence != "measured"),
                    notes=notes,
                )
                ctx.regions.append(region)

                ctx.features.append(
                    DetectedFeature(
                        feature_id=feature_id,
                        feature_type="sphere",
                        evidence_classification=evidence,
                        geometry_origin="reconstructed" if evidence == "measured" else "inferred",
                        units=ctx.options.units,
                        position=[float(x) for x in center],
                        orientation=[float(x) for x in dom_dir],
                        dimensions={
                            "radius": round(radius, 6),
                            "diameter": round(2.0 * radius, 6),
                            "area": round(comp_area, 6),
                        },
                        parameters={
                            "center": [float(x) for x in center],
                            "radius": round(radius, 6),
                            "is_concave": is_concave,
                            "surface_coverage_ratio": round(area_coverage, 4),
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
                )
                detected_count += 1
                claimed_any = True

            if not claimed_any:
                break
