"""Remaining surface segmentation, symmetry/repetition analysis, and CAD-readiness reporting."""

from collections import defaultdict
import math
from uuid import uuid4

import numpy as np
from scipy.spatial import cKDTree

from ...schemas.features import (
    CadReadinessLevel,
    CadReadinessReport,
    DetectedFeature,
    ObjectGeometryClassification,
    SurfaceCharacteristicsSummary,
    SymmetryFinding,
)
from .base import (
    MeshAnalysisContext,
    connected_face_components,
    orthonormal_basis_from_normal,
)


def segment_remaining_surfaces(ctx: MeshAnalysisContext) -> None:
    """Segment all unassigned mesh faces into curved, irregular, or uncertain regions."""
    unassigned = ctx.unassigned_face_indices()
    if len(unassigned) > 0:
        components = connected_face_components(unassigned, ctx.face_adjacency_map)
        min_significant_area = ctx.total_area * 0.005

        for comp in components:
            comp_area = float(np.sum(ctx.face_areas[comp]))
            mean_var = float(np.mean(ctx.face_surface_variation[comp]))
            comp_verts = np.unique(ctx.faces[comp].ravel())

            if len(comp) < 4 or comp_area < min_significant_area:
                region_kind = "uncertain"
                evidence = "unknown"
                uncertain = True
                notes = ["Small fragmented patch; insufficient geometry for reliable classification."]
            elif mean_var <= 0.045:
                region_kind = "curved"
                evidence = "measured"
                uncertain = False
                notes = ["Smooth freeform/curved surface region suitable for NURBS or surface fitting."]
            else:
                region_kind = "irregular"
                evidence = "inferred"
                uncertain = True
                notes = ["High local surface variation indicates irregular, noisy, or textured geometry."]

            region_id = ctx.next_region_id()
            claimed = ctx.claim_faces(comp, region_id)
            if len(claimed) == 0:
                continue

            feature_id = None
            if region_kind in ("curved", "irregular") and comp_area >= ctx.total_area * ctx.options.min_region_area_ratio:
                feature_id = uuid4()
                pts = ctx.vertices[comp_verts]
                centroid = np.mean(pts, axis=0)
                avg_normal = np.mean(ctx.face_normals[claimed] * ctx.face_areas[claimed, None], axis=0)
                _, _, avg_normal = orthonormal_basis_from_normal(avg_normal)
                extent = np.max(pts, axis=0) - np.min(pts, axis=0)
                conf = round(max(0.2, min(0.9, 1.0 - mean_var * 8.0)), 4)

                ctx.features.append(
                    DetectedFeature(
                        feature_id=feature_id,
                        feature_type="curved_surface" if region_kind == "curved" else "irregular_region",
                        evidence_classification=evidence,
                        units=ctx.options.units,
                        position=[float(x) for x in centroid],
                        orientation=[float(x) for x in avg_normal],
                        dimensions={
                            "area": round(comp_area, 6),
                            "extent_x": round(float(extent[0]), 6),
                            "extent_y": round(float(extent[1]), 6),
                            "extent_z": round(float(extent[2]), 6),
                        },
                        parameters={
                            "mean_surface_variation": round(mean_var, 6),
                        },
                        detection_method="surface_variation_segmentation",
                        fitting_error=round(mean_var, 6),
                        max_error=round(float(np.max(ctx.face_surface_variation[claimed])), 6),
                        confidence_score=conf,
                        region_id=region_id,
                        supporting_face_count=int(len(claimed)),
                        supporting_vertex_count=int(len(comp_verts)),
                        warnings=notes if uncertain else [],
                    )
                )

            region = ctx.build_region_segment(
                region_id=region_id,
                face_indices=claimed,
                region_kind=region_kind,
                evidence_classification=evidence,
                assigned_feature_id=feature_id,
                uncertain=uncertain,
                notes=notes,
            )
            ctx.regions.append(region)

    # Populate neighbor_region_ids between touching regions
    neighbor_sets: dict[str, set[str]] = defaultdict(set)
    for f0, f1 in ctx.face_adjacency:
        r0 = ctx.face_region_ids[int(f0)]
        r1 = ctx.face_region_ids[int(f1)]
        if r0 is not None and r1 is not None and r0 != r1:
            neighbor_sets[r0].add(r1)
            neighbor_sets[r1].add(r0)

    for region in ctx.regions:
        region.neighbor_region_ids = sorted(neighbor_sets.get(region.region_id, set()))


def compute_surface_characteristics(ctx: MeshAnalysisContext) -> SurfaceCharacteristicsSummary:
    """Summarize curvature/surface variation, sharp edges, and area ratios across regions."""
    sharp_mask = ctx.face_adjacency_angles_deg >= 35.0
    sharp_count = int(np.sum(sharp_mask))
    sharp_ratio = (
        float(sharp_count / len(ctx.face_adjacency_angles_deg))
        if len(ctx.face_adjacency_angles_deg) > 0
        else 0.0
    )

    area_by_kind: dict[str, float] = defaultdict(float)
    sphere_feature_ids = {f.feature_id for f in ctx.features if f.feature_type == "sphere"}
    spherical_area = 0.0
    for region in ctx.regions:
        area_by_kind[region.region_kind] += region.surface_area
        if region.assigned_feature_id in sphere_feature_ids:
            spherical_area += region.surface_area

    total = max(ctx.total_area, 1e-12)
    return SurfaceCharacteristicsSummary(
        total_vertices=int(len(ctx.vertices)),
        total_faces=int(len(ctx.faces)),
        total_surface_area=round(ctx.total_area, 6),
        mean_surface_variation=round(float(np.mean(ctx.face_surface_variation)), 6),
        max_surface_variation=round(float(np.max(ctx.face_surface_variation)), 6),
        sharp_edge_count=sharp_count,
        sharp_edge_ratio=round(sharp_ratio, 4),
        planar_area_ratio=round(min(1.0, area_by_kind["planar"] / total), 4),
        cylindrical_area_ratio=round(min(1.0, area_by_kind["cylindrical"] / total), 4),
        spherical_area_ratio=round(min(1.0, spherical_area / total), 4),
        curved_area_ratio=round(min(1.0, area_by_kind["curved"] / total), 4),
        irregular_area_ratio=round(
            min(1.0, (area_by_kind["irregular"] + area_by_kind["uncertain"]) / total), 4
        ),
        is_watertight=ctx.is_watertight,
        boundary_loop_count=len(ctx.boundary_loops),
    )


def detect_symmetry_and_repetition(ctx: MeshAnalysisContext) -> list[SymmetryFinding]:
    """Detect candidate bilateral/rotational symmetry and repeated features conservatively."""
    if not ctx.options.detect_symmetry:
        return []

    findings: list[SymmetryFinding] = []
    pts = ctx.vertices
    sample = pts if len(pts) <= 1500 else pts[np.linspace(0, len(pts) - 1, 1500, dtype=int)]
    centroid = np.mean(sample, axis=0)
    centered = sample - centroid
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    tree = cKDTree(sample)

    # 1. Bilateral reflection symmetry across PCA principal axes
    tol = max(ctx.diagonal * 0.035, 1e-4)
    for axis in vt:
        n = axis / max(float(np.linalg.norm(axis)), 1e-12)
        reflected = sample - 2.0 * ((sample - centroid) @ n)[:, None] * n[None, :]
        dists, _ = tree.query(reflected, k=1)
        rms_err = float(np.sqrt(np.mean(np.square(dists))))
        if rms_err <= tol:
            conf = round(max(0.2, min(0.95, 1.0 - (rms_err / (tol * 1.5)))), 4)
            findings.append(
                SymmetryFinding(
                    symmetry_type="bilateral",
                    evidence_classification="measured" if ctx.is_watertight and conf >= 0.7 else "inferred",
                    axis_or_normal=[float(x) for x in n],
                    center_point=[float(x) for x in centroid],
                    order=2,
                    matched_feature_ids=[],
                    symmetry_error=round(rms_err, 6),
                    confidence_score=conf,
                    limitations=(
                        []
                        if ctx.is_watertight
                        else ["Symmetry evaluated on non-watertight mesh; missing regions may mask asymmetry."]
                    ),
                )
            )

    # 2. Rotational symmetry around dominant cylinder axis or PCA axis
    cyls = [f for f in ctx.features if f.feature_type == "cylinder"]
    candidate_rot_axis = (
        np.asarray(cyls[0].orientation, dtype=np.float64) if cyls else vt[0]
    )
    rot_center = np.asarray(cyls[0].position, dtype=np.float64) if cyls else centroid
    candidate_rot_axis /= max(float(np.linalg.norm(candidate_rot_axis)), 1e-12)
    u, v, ax = orthonormal_basis_from_normal(candidate_rot_axis)
    rel = sample - rot_center
    best_order = None
    best_rot_err = float("inf")
    for order in (4, 3, 2):
        angle = 2.0 * math.pi / float(order)
        c, s = math.cos(angle), math.sin(angle)
        pu = rel @ u
        pv = rel @ v
        pax = rel @ ax
        rot_pts = rot_center + (c * pu - s * pv)[:, None] * u + (s * pu + c * pv)[:, None] * v + pax[:, None] * ax
        dists, _ = tree.query(rot_pts, k=1)
        rms_err = float(np.sqrt(np.mean(np.square(dists))))
        if rms_err <= tol and rms_err < best_rot_err:
            best_rot_err = rms_err
            best_order = order

    if best_order is not None:
        conf = round(max(0.2, min(0.95, 1.0 - (best_rot_err / (tol * 1.5)))), 4)
        findings.append(
            SymmetryFinding(
                symmetry_type="rotational",
                evidence_classification="measured" if ctx.is_watertight and conf >= 0.7 else "inferred",
                axis_or_normal=[float(x) for x in ax],
                center_point=[float(x) for x in rot_center],
                order=best_order,
                matched_feature_ids=[c.feature_id for c in cyls],
                symmetry_error=round(best_rot_err, 6),
                confidence_score=conf,
                limitations=["Evaluated via discrete rotational sampling (180/120/90 deg)."],
            )
        )

    # 3. Repeated geometric features (e.g. similar holes, cylinders, or planar pads)
    holes = [f for f in ctx.features if f.feature_type in {"circular_hole", "circular_opening"}]
    if len(holes) >= 2:
        radii = [float(h.dimensions.get("radius") or 0.0) for h in holes]
        mean_r = sum(radii) / len(radii)
        if mean_r > 0 and all(abs(r - mean_r) / mean_r <= 0.1 for r in radii):
            findings.append(
                SymmetryFinding(
                    symmetry_type="repeated_features",
                    evidence_classification="measured" if all(h.evidence_classification == "measured" for h in holes) else "inferred",
                    axis_or_normal=None,
                    center_point=None,
                    order=len(holes),
                    matched_feature_ids=[h.feature_id for h in holes],
                    symmetry_error=round(float(np.std(radii)), 6),
                    confidence_score=0.8,
                    limitations=[],
                )
            )

    if not findings:
        findings.append(
            SymmetryFinding(
                symmetry_type="none_detected",
                evidence_classification="unknown",
                confidence_score=0.0,
                limitations=["No global bilateral, rotational, or repeated feature symmetry exceeded threshold."],
            )
        )

    return findings


def build_cad_readiness_report(
    ctx: MeshAnalysisContext,
    surface_summary: SurfaceCharacteristicsSummary,
) -> CadReadinessReport:
    """Assess downstream CAD strategy and emit structured operation hints without generating CAD."""
    planes = [f for f in ctx.features if f.feature_type == "plane"]
    cyls = [f for f in ctx.features if f.feature_type == "cylinder"]
    spheres = [f for f in ctx.features if f.feature_type == "sphere"]
    holes = [f for f in ctx.features if f.feature_type in {"circular_hole", "circular_opening"}]
    slots = [f for f in ctx.features if f.feature_type == "slot_or_groove"]
    shafts = [f for f in ctx.features if f.feature_type == "boss_or_shaft_section"]

    parametric_area = surface_summary.planar_area_ratio + surface_summary.cylindrical_area_ratio
    spherical_area = surface_summary.spherical_area_ratio
    curved_area = surface_summary.curved_area_ratio
    irregular_area = surface_summary.irregular_area_ratio

    limitations: list[str] = []
    if ctx.options.units == "unknown":
        limitations.append("Coordinate units are unknown; downstream CAD dimensions require scale verification.")
    if not ctx.is_watertight:
        limitations.append(
            f"Source mesh has {len(ctx.boundary_loops)} open boundary loop(s); solid boolean operations may require surface capping or mesh fallback."
        )
    if irregular_area > 0.35:
        limitations.append(
            f"{irregular_area * 100:.1f}% of surface area is irregular or uncertain; full parametric conversion is unreliable."
        )

    feature_confs = [f.confidence_score for f in ctx.features]
    mean_feat_conf = float(np.mean(feature_confs)) if feature_confs else 0.25
    completeness_penalty = 0.0 if ctx.is_watertight else 0.12
    noise_penalty = min(0.35, irregular_area * 0.5)
    overall_conf = round(max(0.05, min(0.98, mean_feat_conf - completeness_penalty - noise_penalty)), 4)

    parametric_feasible = (
        (parametric_area + spherical_area) >= 0.65
        and irregular_area < 0.25
        and (len(planes) + len(cyls) + len(spheres) > 0)
    )
    extrusions_feasible = len(planes) >= 2 or len(cyls) >= 1 or len(shafts) >= 1
    holes_slots_feasible = len(holes) > 0 or len(slots) > 0
    hybrid_feasible = (
        parametric_area >= 0.25 and curved_area >= 0.20 and irregular_area < 0.35
    )
    nurbs_feasible = curved_area >= 0.45 and surface_summary.mean_surface_variation <= 0.05

    if irregular_area >= 0.45 or overall_conf < 0.38 or (len(ctx.features) == 0):
        readiness: CadReadinessLevel = "mesh_fallback_only"
        mesh_fallback = True
        limitations.append("Preserve reconstructed mesh as fallback instead of forcing inaccurate CAD primitives.")
    elif hybrid_feasible:
        readiness = "ready_hybrid"
        mesh_fallback = False
    elif parametric_feasible:
        readiness = "ready_parametric"
        mesh_fallback = False
    elif nurbs_feasible:
        readiness = "ready_freeform_nurbs"
        mesh_fallback = False
    else:
        readiness = "mesh_fallback_only"
        mesh_fallback = True
        limitations.append("Geometry does not satisfy thresholds for parametric or smooth NURBS conversion.")

    operations: list[dict] = []
    if readiness in {"ready_parametric", "ready_hybrid"}:
        if planes:
            operations.append(
                {
                    "operation": "planar_sketch_extrude_or_brep_faces",
                    "feature_ids": [str(p.feature_id) for p in planes],
                    "region_ids": [p.region_id for p in planes],
                }
            )
        if cyls:
            operations.append(
                {
                    "operation": "cylindrical_revolve_or_extrude",
                    "feature_ids": [str(c.feature_id) for c in cyls],
                    "region_ids": [c.region_id for c in cyls],
                }
            )
        if spheres:
            operations.append(
                {
                    "operation": "spherical_primitive_or_revolve",
                    "feature_ids": [str(sp.feature_id) for sp in spheres],
                    "region_ids": [sp.region_id for sp in spheres],
                }
            )
        if holes:
            operations.append(
                {
                    "operation": "hole_boolean_cut",
                    "feature_ids": [str(h.feature_id) for h in holes],
                }
            )
        if slots:
            operations.append(
                {
                    "operation": "slot_profile_cut",
                    "feature_ids": [str(s.feature_id) for s in slots],
                }
            )
    if readiness in {"ready_hybrid", "ready_freeform_nurbs"}:
        curved_feats = [f for f in ctx.features if f.feature_type == "curved_surface"]
        operations.append(
            {
                "operation": "nurbs_surface_fit",
                "feature_ids": [str(cf.feature_id) for cf in curved_feats],
                "region_ids": [r.region_id for r in ctx.regions if r.region_kind == "curved"],
            }
        )
    if mesh_fallback:
        operations.append(
            {
                "operation": "preserve_reconstructed_mesh_fallback",
                "region_ids": [r.region_id for r in ctx.regions],
            }
        )

    return CadReadinessReport(
        overall_readiness=readiness,
        confidence_score=overall_conf,
        units=ctx.options.units,
        parametric_primitives_feasible=parametric_feasible,
        extrusions_and_revolutions_feasible=extrusions_feasible,
        holes_and_slots_feasible=holes_slots_feasible,
        hybrid_cad_feasible=hybrid_feasible,
        freeform_nurbs_feasible=nurbs_feasible,
        mesh_fallback_recommended=mesh_fallback,
        recommended_operations=operations,
        limitations=limitations,
    )


def classify_object_geometry(
    ctx: MeshAnalysisContext,
    surface_summary: SurfaceCharacteristicsSummary,
    cad_readiness: CadReadinessReport,
) -> ObjectGeometryClassification:
    """Classify the overall reconstructed object without forcing primitives on organic shapes."""
    if cad_readiness.overall_readiness == "mesh_fallback_only" or surface_summary.irregular_area_ratio >= 0.45:
        return "irregular_or_insufficient"

    cyl_sph_ratio = surface_summary.cylindrical_area_ratio + surface_summary.spherical_area_ratio
    planes = [f for f in ctx.features if f.feature_type == "plane"]
    cyls = [f for f in ctx.features if f.feature_type == "cylinder"]
    spheres = [f for f in ctx.features if f.feature_type == "sphere"]

    if cad_readiness.overall_readiness == "ready_hybrid" or (
        surface_summary.planar_area_ratio >= 0.20 and surface_summary.curved_area_ratio >= 0.20
    ):
        return "mixed_mechanical_and_freeform"

    if (cyls or spheres) and cyl_sph_ratio >= 0.45 and cyl_sph_ratio >= surface_summary.planar_area_ratio:
        return "rotational"

    if cad_readiness.overall_readiness == "ready_freeform_nurbs" or (
        surface_summary.curved_area_ratio >= 0.50 and not planes and not cyls and not spheres
    ):
        return "organic_freeform"

    if (surface_summary.planar_area_ratio + surface_summary.cylindrical_area_ratio) >= 0.50:
        return "mechanical_prismatic"

    return "irregular_or_insufficient"
