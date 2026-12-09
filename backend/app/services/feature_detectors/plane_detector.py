"""RANSAC planar feature detection and pairwise plane relationship analysis."""

import math
from uuid import uuid4

import numpy as np

from ...schemas.features import DetectedFeature, PlaneRelationship
from .base import (
    FeatureDetector,
    MeshAnalysisContext,
    connected_face_components,
    orthonormal_basis_from_normal,
)


def _refine_plane_pca(
    points: np.ndarray,
    weights: np.ndarray,
    reference_normal: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Refine plane centroid and signed unit normal via weighted PCA."""
    w = np.maximum(weights, 1e-12)
    w_sum = float(np.sum(w))
    centroid = np.sum(points * w[:, None], axis=0) / w_sum
    centered = (points - centroid) * np.sqrt(w)[:, None]
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    normal = vt[-1]
    normal /= max(float(np.linalg.norm(normal)), 1e-12)
    if float(np.dot(normal, reference_normal)) < 0.0:
        normal = -normal
    return centroid, normal


def _is_smooth_curved_patch(
    ctx: MeshAnalysisContext,
    comp_faces: np.ndarray,
    rms_err: float,
    width: float,
    length: float,
) -> bool:
    """Reject patches embedded smoothly in curved/organic regions without sharp or open borders."""
    comp_set = set(int(i) for i in comp_faces)
    smooth_neighbor_count = 0
    sharp_neighbor_count = 0
    for fi in comp_faces:
        f_int = int(fi)
        for nb in ctx.face_adjacency_map.get(f_int, ()):
            if nb not in comp_set:
                key = (min(f_int, nb), max(f_int, nb))
                angle = ctx.face_edge_dihedral_map.get(key, 0.0)
                if 3.0 < angle < 25.0:
                    smooth_neighbor_count += 1
                elif angle >= 25.0:
                    sharp_neighbor_count += 1

    # Check if patch has open mesh boundaries (e.g. an open box missing a face)
    comp_edges = np.sort(ctx.faces[comp_faces][:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1)
    _, edge_counts = np.unique(comp_edges, axis=0, return_counts=True)
    boundary_edge_count = int(np.sum(edge_counts == 1))
    has_open_mesh_boundary = boundary_edge_count > (smooth_neighbor_count + sharp_neighbor_count)

    if smooth_neighbor_count >= 2:
        aspect = length / max(width, 1e-9)
        mean_var = float(np.mean(ctx.face_surface_variation[comp_faces]))
        if len(comp_faces) <= 4 or aspect > 6.0 or mean_var > 0.003 or rms_err > max(ctx.diagonal * 0.001, 1e-4):
            return True

    if sharp_neighbor_count > 0 or has_open_mesh_boundary:
        return False

    return False


class PlanarFeatureDetector(FeatureDetector):
    """Detect planar patches via normal-consistent RANSAC and compute plane relations."""

    detector_name = "planar_ransac"

    def detect(self, ctx: MeshAnalysisContext) -> None:
        dist_thresh = ctx.plane_dist_threshold
        cos_thresh = math.cos(math.radians(7.0))
        min_area = ctx.total_area * ctx.options.min_region_area_ratio
        rng = np.random.default_rng(42)

        detected_planes: list[DetectedFeature] = []
        rejected_faces: set[int] = set()

        for _ in range(ctx.options.max_planes * 4):
            if len(detected_planes) >= ctx.options.max_planes:
                break

            all_unassigned = ctx.unassigned_face_indices()
            pool = np.array(
                [
                    int(f)
                    for f in all_unassigned
                    if int(f) not in rejected_faces and ctx.face_areas[int(f)] > 1e-12
                ],
                dtype=np.int64,
            )
            if len(pool) < 2:
                break
            if float(np.sum(ctx.face_areas[pool])) < min_area:
                break

            # Deterministic area-weighted candidate sampling
            pool_areas = ctx.face_areas[pool]
            probs = pool_areas / float(np.sum(pool_areas))
            n_samples = min(36, len(pool))
            sample_indices = rng.choice(pool, size=n_samples, replace=False, p=probs)

            best_inliers: np.ndarray | None = None
            best_area = 0.0
            best_normal = np.array([0.0, 0.0, 1.0])

            pool_centroids = ctx.face_centroids[pool]
            pool_normals = ctx.face_normals[pool]

            for seed_idx in sample_indices:
                n0 = ctx.face_normals[int(seed_idx)]
                p0 = ctx.face_centroids[int(seed_idx)]
                if float(np.linalg.norm(n0)) < 0.5:
                    continue

                dots = pool_normals @ n0
                dists = np.abs((pool_centroids - p0) @ n0)
                mask = (dots >= cos_thresh) & (dists <= dist_thresh)
                cand_faces = pool[mask]
                cand_area = float(np.sum(ctx.face_areas[cand_faces]))
                if cand_area > best_area:
                    best_area = cand_area
                    best_inliers = cand_faces
                    best_normal = n0

            if best_inliers is None or best_area < min_area:
                break

            # Refine plane on largest connected component of the inlier set
            components = connected_face_components(best_inliers, ctx.face_adjacency_map)
            components.sort(key=lambda c: float(np.sum(ctx.face_areas[c])), reverse=True)

            claimed_any = False
            for comp in components:
                if len(detected_planes) >= ctx.options.max_planes:
                    break
                comp_area = float(np.sum(ctx.face_areas[comp]))
                if comp_area < min_area:
                    continue

                comp_verts = np.unique(ctx.faces[comp].ravel())
                vert_pts = ctx.vertices[comp_verts]
                plane_pt, plane_n = _refine_plane_pca(
                    vert_pts, np.ones(len(vert_pts), dtype=np.float64), best_normal
                )

                # Verify all vertices of the patch lie within plane tolerance
                vert_dists = np.abs((vert_pts - plane_pt) @ plane_n)
                rms_err = float(np.sqrt(np.mean(np.square(vert_dists))))
                max_err = float(np.max(vert_dists))
                normal_align = float(np.mean(ctx.face_normals[comp] @ plane_n))

                if rms_err > dist_thresh * 1.5 or normal_align < math.cos(math.radians(12.0)):
                    rejected_faces.update(int(f) for f in comp)
                    continue

                u, v, plane_n = orthonormal_basis_from_normal(plane_n)
                proj_u = (vert_pts - plane_pt) @ u
                proj_v = (vert_pts - plane_pt) @ v
                width = float(np.max(proj_u) - np.min(proj_u))
                length = float(np.max(proj_v) - np.min(proj_v))

                if _is_smooth_curved_patch(
                    ctx, comp, rms_err, min(width, length), max(width, length)
                ):
                    rejected_faces.update(int(f) for f in comp)
                    continue

                # Confidence based strictly on fitting error, normal agreement, and face support
                err_score = max(0.0, 1.0 - (rms_err / max(dist_thresh * 2.0, 1e-6)))
                norm_score = max(0.0, min(1.0, (normal_align - 0.90) / 0.10))
                confidence = round(max(0.1, min(0.99, 0.55 * err_score + 0.45 * norm_score)), 4)

                evidence = "measured" if confidence >= 0.65 and rms_err <= dist_thresh else "inferred"
                warnings: list[str] = []
                if evidence == "inferred":
                    warnings.append("Elevated planar residual error; boundary or flatness may reflect scan noise.")

                region_id = ctx.next_region_id()
                claimed = ctx.claim_faces(comp, region_id)
                if len(claimed) == 0:
                    continue

                feature_id = uuid4()
                region = ctx.build_region_segment(
                    region_id=region_id,
                    face_indices=claimed,
                    region_kind="planar",
                    evidence_classification=evidence,
                    assigned_feature_id=feature_id,
                    uncertain=(evidence != "measured"),
                    notes=warnings,
                )
                ctx.regions.append(region)

                feature = DetectedFeature(
                    feature_id=feature_id,
                    feature_type="plane",
                    evidence_classification=evidence,
                    units=ctx.options.units,
                    position=[float(x) for x in plane_pt],
                    orientation=[float(x) for x in plane_n],
                    dimensions={
                        "area": round(comp_area, 6),
                        "width": round(min(width, length), 6),
                        "length": round(max(width, length), 6),
                    },
                    parameters={
                        "normal": [float(x) for x in plane_n],
                        "point_on_plane": [float(x) for x in plane_pt],
                        "basis_u": [float(x) for x in u],
                        "basis_v": [float(x) for x in v],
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
                detected_planes.append(feature)
                claimed_any = True

            if not claimed_any:
                rejected_faces.update(int(f) for f in best_inliers)
                continue


def compute_plane_relationships(features: list[DetectedFeature]) -> list[PlaneRelationship]:
    """Compute parallel, coplanar, perpendicular, and angled relationships across planes."""
    planes = [f for f in features if f.feature_type == "plane"]
    relationships: list[PlaneRelationship] = []

    for i in range(len(planes)):
        pa = planes[i]
        na = np.asarray(pa.orientation, dtype=np.float64)
        ca = np.asarray(pa.position, dtype=np.float64)
        for j in range(i + 1, len(planes)):
            pb = planes[j]
            nb = np.asarray(pb.orientation, dtype=np.float64)
            cb = np.asarray(pb.position, dtype=np.float64)

            dot = float(np.clip(np.dot(na, nb), -1.0, 1.0))
            angle_deg = float(math.degrees(math.acos(dot)))
            unsigned_angle = min(angle_deg, 180.0 - angle_deg)

            if unsigned_angle <= 5.0:
                offset = float(abs(np.dot(cb - ca, na)))
                scale_tol = max(
                    0.02 * max(pa.dimensions.get("length") or 1.0, pb.dimensions.get("length") or 1.0),
                    1e-4,
                )
                rel = "coplanar" if (dot > 0.0 and offset <= scale_tol) else "parallel"
                relationships.append(
                    PlaneRelationship(
                        feature_id_a=pa.feature_id,
                        feature_id_b=pb.feature_id,
                        relationship=rel,
                        angle_degrees=round(angle_deg, 3),
                        distance=round(offset, 6),
                    )
                )
            elif abs(angle_deg - 90.0) <= 5.0:
                relationships.append(
                    PlaneRelationship(
                        feature_id_a=pa.feature_id,
                        feature_id_b=pb.feature_id,
                        relationship="perpendicular",
                        angle_degrees=round(angle_deg, 3),
                        distance=None,
                    )
                )
            else:
                relationships.append(
                    PlaneRelationship(
                        feature_id_a=pa.feature_id,
                        feature_id_b=pb.feature_id,
                        relationship="angled",
                        angle_degrees=round(angle_deg, 3),
                        distance=None,
                    )
                )

    return relationships
