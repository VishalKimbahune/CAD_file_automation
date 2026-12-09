"""Circular boundary, cylindrical bore, and hole classification detector."""

import math
from uuid import uuid4

import numpy as np

from ...schemas.features import DetectedFeature
from .base import FeatureDetector, MeshAnalysisContext, orthonormal_basis_from_normal
from .cylinder_detector import _fit_circle_2d_kasa


def _point_near_plane(
    point: np.ndarray,
    plane_feature: DetectedFeature,
    tol: float,
) -> bool:
    p0 = np.asarray(plane_feature.position, dtype=np.float64)
    n = np.asarray(plane_feature.orientation, dtype=np.float64)
    return abs(float(np.dot(point - p0, n))) <= tol


class CircularAndHoleDetector(FeatureDetector):
    """Detect circular holes/openings from concave bores and verified circular boundary loops."""

    detector_name = "circular_bore_and_loop_detector"

    def detect(self, ctx: MeshAnalysisContext) -> None:
        planes = [f for f in ctx.features if f.feature_type == "plane"]
        concave_cyls = [
            f
            for f in ctx.features
            if f.feature_type == "cylinder" and f.parameters.get("is_concave") is True
        ]

        # 1. Classify concave cylindrical bores as through-holes vs blind holes when evidence supports it
        for cyl in concave_cyls:
            axis = np.asarray(cyl.orientation, dtype=np.float64)
            center = np.asarray(cyl.position, dtype=np.float64)
            radius = float(cyl.dimensions["radius"] or 0.0)
            length = float(cyl.dimensions["length"] or 0.0)
            if radius <= 0.0 or length <= 0.0:
                continue

            end_pos = center + 0.5 * length * axis
            end_neg = center - 0.5 * length * axis
            end_tol = max(ctx.plane_dist_threshold * 3.0, length * 0.08)

            # Check if a plane caps either end inside the bore (blind hole bottom) vs surrounds it (open end)
            end_pos_capped = False
            end_neg_capped = False
            end_pos_open_plane = False
            end_neg_open_plane = False

            for pl in planes:
                pl_n = np.asarray(pl.orientation, dtype=np.float64)
                if abs(float(np.dot(pl_n, axis))) < math.cos(math.radians(15.0)):
                    continue
                pl_center = np.asarray(pl.position, dtype=np.float64)
                pl_width = float(pl.dimensions.get("width") or 0.0)

                if _point_near_plane(end_pos, pl, end_tol):
                    dist_to_axis = float(
                        np.linalg.norm((pl_center - end_pos) - np.dot(pl_center - end_pos, axis) * axis)
                    )
                    if dist_to_axis <= radius * 0.6 and pl_width <= radius * 2.6:
                        end_pos_capped = True
                    else:
                        end_pos_open_plane = True

                if _point_near_plane(end_neg, pl, end_tol):
                    dist_to_axis = float(
                        np.linalg.norm((pl_center - end_neg) - np.dot(pl_center - end_neg, axis) * axis)
                    )
                    if dist_to_axis <= radius * 0.6 and pl_width <= radius * 2.6:
                        end_neg_capped = True
                    else:
                        end_neg_open_plane = True

            warnings = list(cyl.warnings)
            if end_pos_capped ^ end_neg_capped and (end_pos_open_plane or end_neg_open_plane):
                hole_kind = "blind_hole"
                evidence = cyl.evidence_classification
            elif (end_pos_open_plane and end_neg_open_plane) or (
                not end_pos_capped and not end_neg_capped and ctx.is_watertight
            ):
                hole_kind = "through_hole"
                evidence = cyl.evidence_classification
            else:
                hole_kind = "unknown"
                evidence = "inferred"
                warnings.append(
                    "Hole termination (through vs. blind) cannot be confirmed from available end geometry."
                )

            ctx.features.append(
                DetectedFeature(
                    feature_id=uuid4(),
                    feature_type="circular_hole",
                    evidence_classification=evidence,
                    units=ctx.options.units,
                    position=cyl.position,
                    orientation=cyl.orientation,
                    dimensions={
                        "radius": round(radius, 6),
                        "diameter": round(2.0 * radius, 6),
                        "depth": round(length, 6),
                    },
                    parameters={
                        "hole_kind": hole_kind,
                        "supporting_cylinder_feature_id": str(cyl.feature_id),
                        "axis": cyl.orientation,
                        "center": cyl.position,
                    },
                    detection_method=f"{self.detector_name}:concave_cylinder",
                    fitting_error=cyl.fitting_error,
                    max_error=cyl.max_error,
                    confidence_score=cyl.confidence_score if evidence == "measured" else round(cyl.confidence_score * 0.85, 4),
                    region_id=cyl.region_id,
                    supporting_face_count=cyl.supporting_face_count,
                    supporting_vertex_count=cyl.supporting_vertex_count,
                    warnings=warnings,
                )
            )

        # 2. Detect circular open boundary loops (only interior loops smaller than bounding extent)
        if not ctx.boundary_loops:
            return

        # Skip loops already explained by a concave cylinder end
        known_bore_centers = [
            (
                np.asarray(c.position, dtype=np.float64),
                np.asarray(c.orientation, dtype=np.float64),
                float(c.dimensions["radius"] or 0.0),
            )
            for c in concave_cyls
        ]

        for loop_verts in ctx.boundary_loops:
            if len(loop_verts) < 8:
                continue
            pts = ctx.vertices[loop_verts]
            centroid = np.mean(pts, axis=0)
            centered = pts - centroid
            _, svals, vt = np.linalg.svd(centered, full_matrices=False)
            loop_normal = vt[-1]
            loop_normal /= max(float(np.linalg.norm(loop_normal)), 1e-12)

            # Check planarity of boundary loop
            planarity_rms = float(np.sqrt(np.mean(np.square(centered @ loop_normal))))
            loop_span = float(np.linalg.norm(np.max(pts, axis=0) - np.min(pts, axis=0)))
            if loop_span <= 1e-5 or planarity_rms > loop_span * 0.08:
                continue

            u, v, loop_normal = orthonormal_basis_from_normal(loop_normal)
            pts_2d = np.column_stack([centered @ u, centered @ v])
            fitted = _fit_circle_2d_kasa(pts_2d, np.ones(len(pts_2d)))
            if fitted is None:
                continue
            cu, cv, radius = fitted
            if radius <= 1e-5 or radius >= ctx.diagonal * 0.45:
                # Large outer scan-cutoff perimeter is NOT an internal circular hole
                continue

            radial_errs = np.abs(np.linalg.norm(pts_2d - np.array([cu, cv]), axis=1) - radius)
            radial_rms = float(np.sqrt(np.mean(np.square(radial_errs))))
            if radial_rms / radius > 0.08:
                continue

            circle_center = centroid + cu * u + cv * v

            # Check if already covered by an existing concave cylinder
            already_covered = False
            for bc, ba, br in known_bore_centers:
                perp_dist = float(np.linalg.norm((circle_center - bc) - np.dot(circle_center - bc, ba) * ba))
                if perp_dist <= max(br * 0.4, ctx.plane_dist_threshold * 3.0) and abs(radius - br) <= max(br * 0.25, ctx.cylinder_dist_threshold * 2.0):
                    already_covered = True
                    break
            if already_covered:
                continue

            # Find adjacent mesh region for linkage
            vert_set = set(int(vi) for vi in loop_verts)
            adjacent_face_mask = np.any(np.isin(ctx.faces, list(vert_set)), axis=1)
            adj_faces = np.flatnonzero(adjacent_face_mask)
            linked_region = "unknown_region"
            for fi in adj_faces:
                if ctx.face_region_ids[int(fi)] is not None:
                    linked_region = str(ctx.face_region_ids[int(fi)])
                    break

            confidence = round(max(0.2, min(0.85, 1.0 - (radial_rms / radius) * 5.0)), 4)
            ctx.features.append(
                DetectedFeature(
                    feature_id=uuid4(),
                    feature_type="circular_opening",
                    evidence_classification="inferred",
                    units=ctx.options.units,
                    position=[float(x) for x in circle_center],
                    orientation=[float(x) for x in loop_normal],
                    dimensions={
                        "radius": round(radius, 6),
                        "diameter": round(2.0 * radius, 6),
                        "depth": None,
                    },
                    parameters={
                        "hole_kind": "open_boundary",
                        "center": [float(x) for x in circle_center],
                        "normal": [float(x) for x in loop_normal],
                        "boundary_vertex_count": int(len(loop_verts)),
                    },
                    detection_method=f"{self.detector_name}:boundary_loop",
                    fitting_error=round(radial_rms, 6),
                    max_error=round(float(np.max(radial_errs)), 6),
                    confidence_score=confidence,
                    region_id=linked_region,
                    supporting_face_count=int(len(adj_faces)),
                    supporting_vertex_count=int(len(loop_verts)),
                    warnings=[
                        "Detected from an open mesh boundary loop without an inner cylindrical wall; depth and hole type are unknown."
                    ],
                )
            )
