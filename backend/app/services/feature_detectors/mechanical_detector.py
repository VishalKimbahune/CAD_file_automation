"""Mechanical feature detector for slots/grooves and coaxial bosses/shaft sections."""

import math
from uuid import uuid4

import numpy as np

from ...schemas.features import DetectedFeature
from .base import FeatureDetector, MeshAnalysisContext


class MechanicalFeatureDetector(FeatureDetector):
    """Detect slots/grooves and stepped bosses/shafts from verified neighbouring features."""

    detector_name = "mechanical_topology_analyzer"

    def detect(self, ctx: MeshAnalysisContext) -> None:
        region_faces: dict[str, set[int]] = {}
        for fi, rid in enumerate(ctx.face_region_ids):
            if rid is not None:
                region_faces.setdefault(rid, set()).add(fi)

        def _regions_adjacent(rid_a: str, rid_b: str) -> bool:
            faces_a = region_faces.get(rid_a, set())
            faces_b = region_faces.get(rid_b, set())
            for fa in faces_a:
                for nb in ctx.face_adjacency_map.get(fa, ()):
                    if nb in faces_b:
                        return True
            return False

        # 1. Slot / groove detection: two opposing inward-facing parallel walls bridged by a perpendicular floor
        planes = [f for f in ctx.features if f.feature_type == "plane"]
        seen_slot_pairs: set[tuple[str, str]] = set()

        for i in range(len(planes)):
            w1 = planes[i]
            n1 = np.asarray(w1.orientation, dtype=np.float64)
            p1 = np.asarray(w1.position, dtype=np.float64)
            for j in range(i + 1, len(planes)):
                w2 = planes[j]
                n2 = np.asarray(w2.orientation, dtype=np.float64)
                p2 = np.asarray(w2.position, dtype=np.float64)

                # Walls of a slot/groove face each other (anti-parallel normals)
                if float(np.dot(n1, n2)) > -math.cos(math.radians(8.0)):
                    continue
                # Inward-facing check: p2 lies in direction of n1 from p1
                separation_vec = p2 - p1
                slot_width = float(np.dot(separation_vec, n1))
                if slot_width <= ctx.plane_dist_threshold * 2.0:
                    continue

                pair_key = tuple(sorted((str(w1.feature_id), str(w2.feature_id))))
                if pair_key in seen_slot_pairs:
                    continue

                # Find a perpendicular floor plane directly adjacent to BOTH side walls
                for floor in planes:
                    if floor.feature_id in (w1.feature_id, w2.feature_id):
                        continue
                    nf = np.asarray(floor.orientation, dtype=np.float64)
                    if abs(float(np.dot(nf, n1))) > math.sin(math.radians(10.0)):
                        continue
                    if not (
                        _regions_adjacent(w1.region_id, floor.region_id)
                        and _regions_adjacent(w2.region_id, floor.region_id)
                    ):
                        continue

                    # Estimate slot depth from wall extent along floor normal, and length along slot axis
                    slot_axis = np.cross(n1, nf)
                    slot_axis /= max(float(np.linalg.norm(slot_axis)), 1e-12)

                    all_slot_faces = np.array(
                        sorted(
                            region_faces.get(w1.region_id, set())
                            | region_faces.get(w2.region_id, set())
                            | region_faces.get(floor.region_id, set())
                        ),
                        dtype=np.int64,
                    )
                    slot_verts = np.unique(ctx.faces[all_slot_faces].ravel())
                    pts = ctx.vertices[slot_verts]
                    pf = np.asarray(floor.position, dtype=np.float64)

                    depth_vals = (pts - pf) @ nf
                    slot_depth = float(np.max(depth_vals) - np.min(depth_vals))
                    axis_vals = pts @ slot_axis
                    slot_length = float(np.max(axis_vals) - np.min(axis_vals))
                    slot_center = 0.5 * (p1 + p2)

                    # Confirm walls actually rise above floor in direction of floor normal
                    w1_height = float(np.dot(p1 - pf, nf))
                    w2_height = float(np.dot(p2 - pf, nf))
                    if w1_height <= 0.0 or w2_height <= 0.0:
                        continue

                    seen_slot_pairs.add(pair_key)
                    avg_err = float((w1.fitting_error + w2.fitting_error + floor.fitting_error) / 3.0)
                    conf = round(
                        min(w1.confidence_score, w2.confidence_score, floor.confidence_score), 4
                    )

                    ctx.features.append(
                        DetectedFeature(
                            feature_id=uuid4(),
                            feature_type="slot_or_groove",
                            evidence_classification="measured",
                            units=ctx.options.units,
                            position=[float(x) for x in slot_center],
                            orientation=[float(x) for x in slot_axis],
                            dimensions={
                                "width": round(slot_width, 6),
                                "depth": round(slot_depth, 6),
                                "length": round(slot_length, 6),
                            },
                            parameters={
                                "wall_a_feature_id": str(w1.feature_id),
                                "wall_b_feature_id": str(w2.feature_id),
                                "floor_feature_id": str(floor.feature_id),
                                "floor_normal": [float(x) for x in nf],
                                "slot_axis": [float(x) for x in slot_axis],
                            },
                            detection_method=f"{self.detector_name}:opposing_walls_with_floor",
                            fitting_error=round(avg_err, 6),
                            max_error=round(max(w1.max_error, w2.max_error, floor.max_error), 6),
                            confidence_score=conf,
                            region_id=floor.region_id,
                            supporting_face_count=int(len(all_slot_faces)),
                            supporting_vertex_count=int(len(slot_verts)),
                            warnings=[],
                        )
                    )
                    break

        # 2. Convex cylindrical bosses and coaxial stepped shaft sections
        convex_cyls = [
            f
            for f in ctx.features
            if f.feature_type == "cylinder" and f.parameters.get("is_concave") is False
        ]
        for idx, cyl in enumerate(convex_cyls):
            axis = np.asarray(cyl.orientation, dtype=np.float64)
            center = np.asarray(cyl.position, dtype=np.float64)
            coaxial_peers: list[str] = []
            for jdx, peer in enumerate(convex_cyls):
                if idx == jdx:
                    continue
                p_axis = np.asarray(peer.orientation, dtype=np.float64)
                if abs(float(np.dot(axis, p_axis))) < math.cos(math.radians(10.0)):
                    continue
                p_center = np.asarray(peer.position, dtype=np.float64)
                delta = p_center - center
                radial_offset = float(np.linalg.norm(delta - np.dot(delta, axis) * axis))
                r_tol = max(
                    0.2 * max(float(cyl.dimensions["radius"] or 0.0), float(peer.dimensions["radius"] or 0.0)),
                    ctx.cylinder_dist_threshold * 3.0,
                )
                if radial_offset <= r_tol:
                    coaxial_peers.append(str(peer.feature_id))

            adjacent_to_plane = any(_regions_adjacent(cyl.region_id, pl.region_id) for pl in planes)
            if coaxial_peers or adjacent_to_plane:
                ctx.features.append(
                    DetectedFeature(
                        feature_id=uuid4(),
                        feature_type="boss_or_shaft_section",
                        evidence_classification=cyl.evidence_classification,
                        units=ctx.options.units,
                        position=cyl.position,
                        orientation=cyl.orientation,
                        dimensions=dict(cyl.dimensions),
                        parameters={
                            "supporting_cylinder_feature_id": str(cyl.feature_id),
                            "coaxial_peer_feature_ids": coaxial_peers,
                            "is_stepped_shaft_section": bool(coaxial_peers),
                        },
                        detection_method=f"{self.detector_name}:convex_cylinder_relation",
                        fitting_error=cyl.fitting_error,
                        max_error=cyl.max_error,
                        confidence_score=cyl.confidence_score,
                        region_id=cyl.region_id,
                        supporting_face_count=cyl.supporting_face_count,
                        supporting_vertex_count=cyl.supporting_vertex_count,
                        warnings=list(cyl.warnings),
                    )
                )
