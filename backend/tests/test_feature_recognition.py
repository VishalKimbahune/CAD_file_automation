"""Tests for general-purpose geometric understanding, segmentation, and feature recognition."""

from collections.abc import Iterator
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import numpy as np
import open3d as o3d
import pytest
import trimesh

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.services.storage_service import atomic_write_json, ensure_mesh_job_directories, get_mesh_job_paths


def _register_completed_mesh_job(
    settings: Settings,
    project_id: str,
    mesh: o3d.geometry.TriangleMesh | trimesh.Trimesh,
    filename: str = "synthetic.ply",
) -> tuple[str, Path, str]:
    """Persist a completed Step 8 mesh job artifact directly for Step 9 analysis tests."""
    job_id = str(uuid4())
    mesh_paths = get_mesh_job_paths(settings, __import__("uuid").UUID(project_id), __import__("uuid").UUID(job_id))
    ensure_mesh_job_directories(mesh_paths)

    if isinstance(mesh, trimesh.Trimesh):
        o3d_mesh = o3d.geometry.TriangleMesh(
            o3d.utility.Vector3dVector(np.asarray(mesh.vertices, dtype=np.float64)),
            o3d.utility.Vector3iVector(np.asarray(mesh.faces, dtype=np.int32)),
        )
    else:
        o3d_mesh = mesh

    o3d_mesh.compute_vertex_normals()
    assert o3d.io.write_triangle_mesh(str(mesh_paths.raw_mesh_ply_file), o3d_mesh)
    assert o3d.io.write_triangle_mesh(str(mesh_paths.optimized_mesh_ply_file), o3d_mesh)
    raw_size = int(mesh_paths.raw_mesh_ply_file.stat().st_size)
    opt_size = int(mesh_paths.optimized_mesh_ply_file.stat().st_size)
    file_hash = hashlib.sha256(mesh_paths.optimized_mesh_ply_file.read_bytes()).hexdigest()

    aabb = o3d_mesh.get_axis_aligned_bounding_box()
    bbox = {
        "min_bound": [float(v) for v in aabb.get_min_bound()],
        "max_bound": [float(v) for v in aabb.get_max_bound()],
        "extent": [float(v) for v in aabb.get_extent()],
        "center": [float(v) for v in aabb.get_center()],
    }

    meta_file = settings.resolved_storage_dir / "projects" / project_id / "metadata" / "meshes.json"
    existing = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else []
    existing.append(
        {
            "job_id": job_id,
            "project_id": project_id,
            "status": "completed",
            "stage": "completed",
            "algorithm": "ball_pivoting",
            "source_pointcloud_job_id": None,
            "source_filename": filename,
            "source_format": "ply",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "started_at": datetime.now(timezone.utc).isoformat(),
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "parameters": {},
            "algorithm_parameters_used": {},
            "raw_mesh_vertex_count": len(o3d_mesh.vertices),
            "raw_mesh_triangle_count": len(o3d_mesh.triangles),
            "raw_mesh_bounding_box": bbox,
            "raw_mesh_file_size": raw_size,
            "optimized_mesh_file_size": opt_size,
            "preview_glb_file_size": None,
            "quality_report": {
                "vertex_count": len(o3d_mesh.vertices),
                "triangle_count": len(o3d_mesh.triangles),
                "is_watertight": bool(o3d_mesh.is_watertight()),
                "is_winding_consistent": True,
                "is_edge_manifold": bool(o3d_mesh.is_edge_manifold(allow_boundary_edges=True)),
                "is_vertex_manifold": bool(o3d_mesh.is_vertex_manifold()),
                "euler_number": 2,
                "connected_components": 1,
                "boundary_edge_count": 0,
                "boundary_loop_count": 0,
                "surface_area": 1.0,
                "volume": 1.0 if o3d_mesh.is_watertight() else None,
                "bounding_box": bbox,
                "deviation_from_input": {
                    "measured_point_count": len(o3d_mesh.vertices),
                    "mean_distance": 0.0,
                    "rms_distance": 0.0,
                    "percentile_95_distance": 0.0,
                    "max_distance": 0.0,
                },
            },
            "geometry_profile": {
                "sharp_edge_ratio": 0.1,
                "planar_or_orthogonal_ratio": 0.8,
                "smooth_curved_ratio": 0.1,
                "supports_hybrid_decomposition": False,
                "parametric_candidate_ratio": 0.8,
                "freeform_candidate_ratio": 0.1,
                "recommended_cad_strategy": "parametric_primitives",
                "confidence_score": 0.9,
                "warnings": [],
            },
            "geometry_provenance": {
                "measured_source": f"uploaded_point_cloud:{filename}",
                "reconstructed_surface": "ball_pivoting",
                "extrapolated_gap_filling": False,
                "hole_filling_applied": False,
                "smoothing_applied": False,
                "decimation_applied": False,
                "scale_modified": False,
                "notes": [],
            },
            "workspace_relative_path": mesh_paths.workspace_relative_path,
            "raw_mesh_relative_path": mesh_paths.raw_mesh_relative_path,
            "optimized_mesh_relative_path": mesh_paths.optimized_mesh_relative_path,
            "preview_glb_relative_path": None,
            "error_message": None,
        }
    )
    atomic_write_json(meta_file, existing)
    return job_id, mesh_paths.optimized_mesh_ply_file, file_hash


def _make_plate_with_through_hole_mesh(
    outer_w: float = 2.0,
    outer_h: float = 2.0,
    thickness: float = 0.5,
    hole_radius: float = 0.4,
    n_seg: int = 36,
) -> trimesh.Trimesh:
    """Construct a watertight rectangular plate centered at (0,0) with a cylindrical through-hole."""
    hw, hh = outer_w * 0.5, outer_h * 0.5
    angles = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)
    inner_xy = np.column_stack([hole_radius * np.cos(angles), hole_radius * np.sin(angles)])
    # Map each radial ray to the square outer boundary for clean ring triangulation
    cos_a = np.cos(angles)
    sin_a = np.sin(angles)
    scale_x = np.divide(hw, np.abs(cos_a), out=np.full_like(cos_a, np.inf), where=np.abs(cos_a) > 1e-9)
    scale_y = np.divide(hh, np.abs(sin_a), out=np.full_like(sin_a, np.inf), where=np.abs(sin_a) > 1e-9)
    outer_r = np.minimum(scale_x, scale_y)
    outer_xy = np.column_stack([outer_r * cos_a, outer_r * sin_a])

    # Vertices: 0..n-1 top inner, n..2n-1 top outer, 2n..3n-1 bot inner, 3n..4n-1 bot outer
    z_top = np.full((n_seg, 1), thickness * 0.5)
    z_bot = np.full((n_seg, 1), -thickness * 0.5)
    verts = np.vstack(
        [
            np.hstack([inner_xy, z_top]),
            np.hstack([outer_xy, z_top]),
            np.hstack([inner_xy, z_bot]),
            np.hstack([outer_xy, z_bot]),
        ]
    )

    faces: list[list[int]] = []
    for i in range(n_seg):
        j = (i + 1) % n_seg
        ti, tj = i, j
        to_i, to_j = n_seg + i, n_seg + j
        bi, bj = 2 * n_seg + i, 2 * n_seg + j
        bo_i, bo_j = 3 * n_seg + i, 3 * n_seg + j

        # Top annulus (+Z)
        faces.append([ti, to_i, to_j])
        faces.append([ti, to_j, tj])
        # Bottom annulus (-Z)
        faces.append([bi, bo_j, bo_i])
        faces.append([bi, bj, bo_j])
        # Outer walls
        faces.append([to_i, bo_i, bo_j])
        faces.append([to_i, bo_j, to_j])
        # Inner cylindrical bore wall (normals pointing inward toward (0,0))
        faces.append([ti, tj, bj])
        faces.append([ti, bj, bi])

    tm = trimesh.Trimesh(vertices=verts, faces=np.array(faces, dtype=np.int64), process=True)
    return tm


def _make_stepped_shaft_mesh() -> trimesh.Trimesh:
    """Construct a multi-section stepped shaft with 3 coaxial cylinders."""
    c1 = trimesh.creation.cylinder(radius=0.8, height=0.8, sections=36)
    c1.apply_translation([0.0, 0.0, 0.4])
    c2 = trimesh.creation.cylinder(radius=0.5, height=1.0, sections=36)
    c2.apply_translation([0.0, 0.0, 1.3])
    c3 = trimesh.creation.cylinder(radius=0.3, height=0.8, sections=36)
    c3.apply_translation([0.0, 0.0, 2.2])
    return trimesh.util.concatenate([c1, c2, c3])


def _make_slotted_block_mesh() -> trimesh.Trimesh:
    """Construct a watertight U-shaped slotted block with exact analytical faces."""
    # 2D profile in X-Z extruded along Y in [0, 2.0]:
    # Outer X in [0, 2.0], Z in [0, 1.0]; slot X in [0.7, 1.3], Z in [0.5, 1.0]
    poly = np.array(
        [
            [0.0, 0.0],
            [2.0, 0.0],
            [2.0, 1.0],
            [1.3, 1.0],
            [1.3, 0.5],
            [0.7, 0.5],
            [0.7, 1.0],
            [0.0, 1.0],
        ]
    )
    from shapely.geometry import Polygon  # noqa: F401 - check availability? Fallback without shapely below!
    raise RuntimeError("unused")


def _make_slotted_block_mesh_pure() -> trimesh.Trimesh:
    """Construct a single connected watertight U-shaped slotted block without shapely."""
    # U-shaped 2D profile in X-Z (8 vertices) at Y=0 and Y=2.0
    # Outer X in [0, 2.0], Z in [0, 1.0]; slot X in [0.7, 1.3], Z in [0.5, 1.0]
    profile_xz = np.array(
        [
            [0.0, 0.0],  # 0
            [2.0, 0.0],  # 1
            [2.0, 1.0],  # 2
            [1.3, 1.0],  # 3
            [1.3, 0.5],  # 4
            [0.7, 0.5],  # 5
            [0.7, 1.0],  # 6
            [0.0, 1.0],  # 7
        ],
        dtype=np.float64,
    )
    n = len(profile_xz)
    front = np.column_stack([profile_xz[:, 0], np.zeros(n), profile_xz[:, 1]])
    back = np.column_stack([profile_xz[:, 0], np.full(n, 2.0), profile_xz[:, 1]])
    verts = np.vstack([front, back])

    # Triangulate the 3 rectangles of the U-shape on front (y=0) and back (y=2)
    # Left leg: (0, 5, 6, 7), Bottom bar: (0, 1, 4, 5), Right leg: (1, 2, 3, 4) -> split along X=0.7, 1.3
    # Actually simplest exact split uses bottom strip z in [0, 0.5] + left leg + right leg:
    # Add two interior split points at (0.7, 0.0) [idx 8 front, 18 back] and (1.3, 0.0) [idx 9 front, 19 back]
    extra_front = np.array([[0.7, 0.0, 0.0], [1.3, 0.0, 0.0]])
    extra_back = np.array([[0.7, 2.0, 0.0], [1.3, 2.0, 0.0]])
    verts = np.vstack([front, extra_front, back, extra_back])  # 0..9 front, 10..19 back

    faces: list[list[int]] = []
    # Front face (y=0, outward normal -Y)
    faces.extend([[0, 8, 5], [0, 5, 7], [5, 6, 7]])
    faces.extend([[8, 9, 4], [8, 4, 5]])
    faces.extend([[9, 1, 4], [1, 3, 4], [1, 2, 3]])
    # Back face (y=2, outward normal +Y)
    o = 10
    faces.extend([[o + 0, o + 5, o + 8], [o + 0, o + 7, o + 5], [o + 5, o + 7, o + 6]])
    faces.extend([[o + 8, o + 4, o + 9], [o + 8, o + 5, o + 4]])
    faces.extend([[o + 9, o + 4, o + 1], [o + 1, o + 4, o + 3], [o + 1, o + 3, o + 2]])

    # Perimeter side walls connecting front ring to back ring with outward normals
    ring = [0, 8, 9, 1, 2, 3, 4, 5, 6, 7]
    for k in range(len(ring)):
        u = ring[k]
        v = ring[(k + 1) % len(ring)]
        faces.append([u, o + v, v])
        faces.append([u, o + u, o + v])

    tm = trimesh.Trimesh(vertices=verts, faces=np.array(faces, dtype=np.int64), process=True)
    assert tm.is_watertight
    assert tm.volume > 0
    return tm


@pytest.fixture()
def feat_settings(tmp_path: Path) -> Settings:
    """Provide isolated Settings for Step 9 feature recognition tests."""
    return Settings(
        storage_dir=tmp_path / "storage",
        mesh_workspace_dir=tmp_path / "reconstruction" / "mesh",
        geometry_workspace_dir=tmp_path / "geometry",
    )


@pytest.fixture()
def feat_client(feat_settings: Settings) -> Iterator[TestClient]:
    """Yield a TestClient configured with isolated temporary storage."""
    with TestClient(create_app(settings=feat_settings)) as client:
        yield client


def _create_project(client: TestClient, name: str = "Feature Test") -> str:
    resp = client.post("/api/v1/projects", json={"name": name})
    assert resp.status_code == 201
    return resp.json()["project_id"]


def _run_feature_job(
    client: TestClient,
    project_id: str,
    mesh_job_id: str,
    options: dict | None = None,
) -> dict:
    payload = {"mesh_job_id": mesh_job_id, "options": options or {}}
    start_resp = client.post(f"/api/v1/projects/{project_id}/features", json=payload)
    assert start_resp.status_code == 202
    job_id = start_resp.json()["job_id"]

    job_resp = client.get(f"/api/v1/projects/{project_id}/features/{job_id}")
    assert job_resp.status_code == 200
    assert job_resp.json()["status"] == "completed"

    report_resp = client.get(f"/api/v1/projects/{project_id}/features/{job_id}/report")
    assert report_resp.status_code == 200
    return report_resp.json()


def test_rectangular_block_planes_dimensions_and_source_immutability(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify planar detection, dimensions, units='unknown', and source mesh immutability."""
    project_id = _create_project(feat_client, "Rectangular Block")
    box = trimesh.creation.box(extents=[2.0, 1.2, 0.6])
    mesh_job_id, mesh_path, original_hash = _register_completed_mesh_job(
        feat_settings, project_id, box, "block.ply"
    )

    report = _run_feature_job(feat_client, project_id, mesh_job_id)
    assert report["units"] == "unknown"
    assert report["coordinate_system_preserved"] is True
    assert report["source_mesh_modified"] is False
    assert hashlib.sha256(mesh_path.read_bytes()).hexdigest() == original_hash

    # Bounding box preserved without scaling
    extents = sorted(report["bounding_box"]["extent"])
    assert np.allclose(extents, [0.6, 1.2, 2.0], atol=1e-4)

    planes = [f for f in report["features"] if f["feature_type"] == "plane"]
    assert len(planes) == 6
    assert all(p["evidence_classification"] == "measured" for p in planes)
    assert all(p["units"] == "unknown" for p in planes)
    assert all(p["confidence_score"] >= 0.8 for p in planes)

    # No false cylinders or holes detected on solid block
    assert [f for f in report["features"] if f["feature_type"] == "cylinder"] == []
    assert [f for f in report["features"] if f["feature_type"] in {"circular_hole", "circular_opening"}] == []

    rels = report["plane_relationships"]
    rel_types = {r["relationship"] for r in rels}
    assert "parallel" in rel_types
    assert "perpendicular" in rel_types
    assert report["cad_readiness"]["overall_readiness"] == "ready_parametric"
    assert report["cad_readiness"]["parametric_primitives_feasible"] is True


def test_cylinder_detection_and_measurements(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify exterior cylinder detection accurately measures radius, length, and axis."""
    project_id = _create_project(feat_client, "Cylinder")
    cyl = trimesh.creation.cylinder(radius=0.5, height=1.8, sections=40)
    mesh_job_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, cyl, "cyl.ply")

    report = _run_feature_job(feat_client, project_id, mesh_job_id)
    cyls = [f for f in report["features"] if f["feature_type"] == "cylinder"]
    assert len(cyls) == 1
    det = cyls[0]
    assert det["evidence_classification"] == "measured"
    assert abs(det["dimensions"]["radius"] - 0.5) < 0.03
    assert abs(det["dimensions"]["diameter"] - 1.0) < 0.06
    assert abs(det["dimensions"]["length"] - 1.8) < 0.05
    assert det["parameters"]["is_concave"] is False
    assert det["confidence_score"] >= 0.75

    # Should not invent holes on a solid cylinder
    holes = [f for f in report["features"] if f["feature_type"] == "circular_hole"]
    assert holes == []


def test_block_with_cylindrical_through_hole(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify concave bore and through-hole classification with accurate radius and depth."""
    project_id = _create_project(feat_client, "Plate With Hole")
    plate = _make_plate_with_through_hole_mesh(outer_w=2.0, outer_h=2.0, thickness=0.6, hole_radius=0.35)
    mesh_job_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, plate, "plate.ply")

    report = _run_feature_job(feat_client, project_id, mesh_job_id)
    holes = [f for f in report["features"] if f["feature_type"] == "circular_hole"]
    assert len(holes) == 1
    hole = holes[0]
    assert hole["evidence_classification"] == "measured"
    assert hole["parameters"]["hole_kind"] == "through_hole"
    assert abs(hole["dimensions"]["radius"] - 0.35) < 0.03
    assert abs(hole["dimensions"]["depth"] - 0.6) < 0.05
    assert report["cad_readiness"]["holes_and_slots_feasible"] is True


def test_multi_section_stepped_shaft(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify multi-section stepped shaft detects coaxial cylinder sections."""
    project_id = _create_project(feat_client, "Stepped Shaft")
    shaft = _make_stepped_shaft_mesh()
    mesh_job_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, shaft, "shaft.ply")

    report = _run_feature_job(feat_client, project_id, mesh_job_id)
    cyls = [f for f in report["features"] if f["feature_type"] == "cylinder"]
    assert len(cyls) == 3
    radii = sorted(c["dimensions"]["radius"] for c in cyls)
    assert np.allclose(radii, [0.3, 0.5, 0.8], atol=0.04)

    shaft_sections = [f for f in report["features"] if f["feature_type"] == "boss_or_shaft_section"]
    assert len(shaft_sections) == 3
    assert all(s["parameters"]["is_stepped_shaft_section"] is True for s in shaft_sections)


def test_block_with_slot_or_groove(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify slot/groove detection measures width and depth between opposing walls."""
    project_id = _create_project(feat_client, "Slotted Block")
    slotted = _make_slotted_block_mesh_pure()
    mesh_job_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, slotted, "slot.ply")

    report = _run_feature_job(feat_client, project_id, mesh_job_id)
    slots = [f for f in report["features"] if f["feature_type"] == "slot_or_groove"]
    assert len(slots) >= 1
    # Expected slot width = 1.3 - 0.7 = 0.6, depth = 0.5
    matching = [s for s in slots if abs(s["dimensions"]["width"] - 0.6) < 0.05]
    assert len(matching) >= 1
    assert abs(matching[0]["dimensions"]["depth"] - 0.5) < 0.05
    assert matching[0]["evidence_classification"] == "measured"


def test_mixed_planar_and_curved_geometry(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify mixed planar + curved object triggers hybrid segmentation and CAD readiness."""
    project_id = _create_project(feat_client, "Mixed Planar Curved")
    # Planar box base + offset curved icosphere dome
    box = trimesh.creation.box(extents=[2.0, 2.0, 0.6])
    box.apply_translation([0.0, 0.0, -0.3])
    dome = trimesh.creation.icosphere(subdivisions=3, radius=0.9)
    dome.apply_translation([0.0, 0.0, 0.3])
    mixed = trimesh.util.concatenate([box, dome])

    mesh_job_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, mixed, "mixed.ply")
    report = _run_feature_job(feat_client, project_id, mesh_job_id)

    region_kinds = {r["region_kind"] for r in report["regions"]}
    assert "planar" in region_kinds
    assert "curved" in region_kinds
    assert report["cad_readiness"]["hybrid_cad_feasible"] is True
    assert report["cad_readiness"]["overall_readiness"] == "ready_hybrid"


def test_irregular_organic_mesh_not_forced_into_primitives(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify irregular/organic mesh is not forced into bogus planes or cylinders."""
    project_id = _create_project(feat_client, "Organic Blob")
    rng = np.random.default_rng(77)
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    verts = sphere.vertices.copy()
    # Apply smooth multi-frequency organic undulations
    r_mod = (
        1.0
        + 0.25 * np.sin(3.0 * verts[:, 0]) * np.cos(2.0 * verts[:, 1])
        + 0.18 * np.cos(4.0 * verts[:, 2])
        + rng.normal(scale=0.01, size=len(verts))
    )
    organic = trimesh.Trimesh(vertices=verts * r_mod[:, None], faces=sphere.faces, process=False)

    mesh_job_id, _, _ = _register_completed_mesh_job(
        feat_settings, project_id, organic, "organic.ply"
    )
    report = _run_feature_job(feat_client, project_id, mesh_job_id)

    planes = [f for f in report["features"] if f["feature_type"] == "plane"]
    cyls = [f for f in report["features"] if f["feature_type"] == "cylinder"]
    assert len(planes) == 0
    assert len(cyls) == 0
    assert report["cad_readiness"]["overall_readiness"] in {
        "ready_freeform_nurbs",
        "mesh_fallback_only",
    }


def test_noisy_incomplete_and_non_watertight_meshes(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify non-watertight & noisy meshes report honest uncertainty without inventing holes."""
    project_id = _create_project(feat_client, "Noisy Incomplete")

    # Case 1: Open noisy hemisphere (non-watertight) -> must NOT invent circular holes
    rng = np.random.default_rng(12)
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    face_centers = np.mean(sphere.vertices[sphere.faces], axis=1)
    top_faces = sphere.faces[face_centers[:, 2] > 0.0]
    noisy_verts = sphere.vertices + rng.normal(scale=0.04, size=sphere.vertices.shape)
    open_hemi = trimesh.Trimesh(vertices=noisy_verts, faces=top_faces, process=True)

    hemi_mesh_id, _, _ = _register_completed_mesh_job(
        feat_settings, project_id, open_hemi, "open_hemi.ply"
    )
    hemi_report = _run_feature_job(feat_client, project_id, hemi_mesh_id)
    assert hemi_report["surface_characteristics"]["is_watertight"] is False
    assert hemi_report["surface_characteristics"]["boundary_loop_count"] >= 1
    assert [f for f in hemi_report["features"] if f["feature_type"] == "circular_hole"] == []
    assert len(hemi_report["cad_readiness"]["limitations"]) >= 1

    # Case 2: Open box (missing top face) -> detects 5 planes, non-watertight, no fake holes
    box = trimesh.creation.box(extents=[1.0, 1.0, 1.0])
    non_top_faces = box.faces[box.face_normals[:, 2] < 0.9]
    open_box = trimesh.Trimesh(vertices=box.vertices, faces=non_top_faces, process=True)
    open_box_id, _, _ = _register_completed_mesh_job(
        feat_settings, project_id, open_box, "open_box.ply"
    )
    box_report = _run_feature_job(feat_client, project_id, open_box_id)
    assert box_report["surface_characteristics"]["is_watertight"] is False
    assert len([f for f in box_report["features"] if f["feature_type"] == "plane"]) == 5
    assert [f for f in box_report["features"] if f["feature_type"] == "circular_hole"] == []


def test_invalid_ids_requests_and_unfinished_feature_states(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify error handling for invalid UUIDs, missing mesh jobs, and unfinished states."""
    missing = str(uuid4())
    assert feat_client.get(f"/api/v1/projects/{missing}/features").status_code == 404
    assert feat_client.get("/api/v1/projects/bad-uuid/features").status_code == 422

    project_id = _create_project(feat_client)
    assert (
        feat_client.post(
            f"/api/v1/projects/{project_id}/features",
            json={"mesh_job_id": missing},
        ).status_code
        == 404
    )
    assert (
        feat_client.get(f"/api/v1/projects/{project_id}/features/{missing}").status_code == 404
    )
    assert (
        feat_client.get(f"/api/v1/projects/{project_id}/features/not-a-uuid").status_code == 422
    )

    # Unfinished feature job -> /report returns 409 Conflict
    pending_job_id = str(uuid4())
    meta_file = (
        feat_settings.resolved_storage_dir / "projects" / project_id / "metadata" / "features.json"
    )
    atomic_write_json(
        meta_file,
        [
            {
                "job_id": pending_job_id,
                "project_id": project_id,
                "mesh_job_id": missing,
                "status": "processing",
                "stage": "processing",
                "source_mesh_variant": "optimized",
                "units": "unknown",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "options": {},
                "workspace_relative_path": f"{project_id}/{pending_job_id}",
            }
        ],
    )
    assert (
        feat_client.get(
            f"/api/v1/projects/{project_id}/features/{pending_job_id}/report"
        ).status_code
        == 409
    )

    # Verify job listing works
    list_resp = feat_client.get(f"/api/v1/projects/{project_id}/features")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1


def test_sphere_detection_classification_and_provenance(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify spherical primitive detection, exact center/radius, provenance, and classification."""
    project_id = _create_project(feat_client, "Sphere Provenance")

    # Seed a completed reconstruction record to verify upstream provenance tracking
    recon_job_id = str(uuid4())
    recon_meta = (
        feat_settings.resolved_storage_dir
        / "projects"
        / project_id
        / "metadata"
        / "reconstructions.json"
    )
    atomic_write_json(
        recon_meta,
        [
            {
                "job_id": recon_job_id,
                "project_id": project_id,
                "status": "completed",
            }
        ],
    )

    sphere = trimesh.creation.icosphere(subdivisions=3, radius=0.75)
    sphere.apply_translation([1.2, -0.5, 0.4])
    mesh_job_id, mesh_path, original_hash = _register_completed_mesh_job(
        feat_settings, project_id, sphere, "sphere_ball.ply"
    )

    report = _run_feature_job(feat_client, project_id, mesh_job_id)
    assert hashlib.sha256(mesh_path.read_bytes()).hexdigest() == original_hash

    spheres = [f for f in report["features"] if f["feature_type"] == "sphere"]
    assert len(spheres) == 1
    sp = spheres[0]
    assert sp["evidence_classification"] == "measured"
    assert sp["geometry_origin"] == "reconstructed"
    assert abs(sp["dimensions"]["radius"] - 0.75) < 0.03
    assert np.allclose(sp["position"], [1.2, -0.5, 0.4], atol=0.03)
    assert sp["confidence_score"] >= 0.85

    assert report["geometry_classification"] == "rotational"
    assert report["surface_characteristics"]["spherical_area_ratio"] >= 0.9
    assert report["coordinate_system"]["units"] == "unknown"
    assert report["coordinate_system"]["axes_preserved"] is True
    assert report["coordinate_system"]["scale_modified"] is False
    assert report["provenance"]["mesh_job_id"] == mesh_job_id
    assert report["provenance"]["source_filename"] == "sphere_ball.ply"
    assert recon_job_id in report["provenance"]["reconstruction_job_ids"]


def test_geometry_classification_categories_and_quality_warnings(
    feat_client: TestClient,
    feat_settings: Settings,
) -> None:
    """Verify general-purpose classification across prismatic, rotational, mixed, and incomplete objects."""
    project_id = _create_project(feat_client, "Classification Suite")

    block = trimesh.creation.box(extents=[2.0, 1.0, 0.8])
    block_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, block, "block.ply")
    block_report = _run_feature_job(feat_client, project_id, block_id)
    assert block_report["geometry_classification"] == "mechanical_prismatic"

    shaft = _make_stepped_shaft_mesh()
    shaft_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, shaft, "shaft.ply")
    shaft_report = _run_feature_job(feat_client, project_id, shaft_id)
    assert shaft_report["geometry_classification"] == "rotational"

    box = trimesh.creation.box(extents=[2.0, 2.0, 0.6])
    box.apply_translation([0.0, 0.0, -0.3])
    dome = trimesh.creation.icosphere(subdivisions=3, radius=0.9)
    dome.apply_translation([0.0, 0.0, 0.3])
    mixed = trimesh.util.concatenate([box, dome])
    mixed_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, mixed, "mixed.ply")
    mixed_report = _run_feature_job(feat_client, project_id, mixed_id)
    assert mixed_report["geometry_classification"] == "mixed_mechanical_and_freeform"

    # Open incomplete mesh propagates quality warnings honestly
    open_faces = block.faces[block.face_normals[:, 2] < 0.9]
    open_box = trimesh.Trimesh(vertices=block.vertices, faces=open_faces, process=True)
    open_id, _, _ = _register_completed_mesh_job(feat_settings, project_id, open_box, "open.ply")
    open_report = _run_feature_job(feat_client, project_id, open_id)
    assert any("not watertight" in w.lower() for w in open_report["mesh_quality_warnings"])
