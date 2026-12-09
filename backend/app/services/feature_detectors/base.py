"""Shared mesh analysis context, differential geometry utilities, and detector base class."""

from abc import ABC, abstractmethod
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import open3d as o3d
from scipy.spatial import cKDTree
import trimesh

from ...schemas.features import (
    DetectedFeature,
    FeatureRecognitionOptions,
    MeshRegionSegment,
)
from ...schemas.pointcloud import BoundingBoxStats


def orthonormal_basis_from_normal(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Construct a right-handed orthonormal basis (u, v, n) from a unit normal vector."""
    n = np.asarray(normal, dtype=np.float64)
    norm = float(np.linalg.norm(n))
    if norm < 1e-12:
        n = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    else:
        n = n / norm

    helper = (
        np.array([1.0, 0.0, 0.0], dtype=np.float64)
        if abs(n[0]) < 0.9
        else np.array([0.0, 1.0, 0.0], dtype=np.float64)
    )
    u = np.cross(n, helper)
    u /= max(float(np.linalg.norm(u)), 1e-12)
    v = np.cross(n, u)
    v /= max(float(np.linalg.norm(v)), 1e-12)
    return u, v, n


def compute_bounding_box_from_points(points: np.ndarray) -> BoundingBoxStats:
    """Compute axis-aligned bounding box metrics without modifying coordinates."""
    min_b = np.min(points, axis=0)
    max_b = np.max(points, axis=0)
    extent = max_b - min_b
    center = 0.5 * (min_b + max_b)
    return BoundingBoxStats(
        min_bound=[float(v) for v in min_b],
        max_bound=[float(v) for v in max_b],
        extent=[float(v) for v in extent],
        center=[float(v) for v in center],
    )


def connected_face_components(
    face_indices: np.ndarray,
    face_adjacency_map: dict[int, list[int]],
) -> list[np.ndarray]:
    """Split a subset of face indices into edge-connected components."""
    allowed = set(int(i) for i in face_indices)
    visited: set[int] = set()
    components: list[np.ndarray] = []

    for start in face_indices:
        s = int(start)
        if s in visited:
            continue
        comp: list[int] = []
        queue = deque([s])
        visited.add(s)
        while queue:
            curr = queue.popleft()
            comp.append(curr)
            for nxt in face_adjacency_map.get(curr, ()):
                if nxt in allowed and nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        components.append(np.array(comp, dtype=np.int64))

    return components


def _compute_vertex_surface_variation(vertices: np.ndarray) -> np.ndarray:
    """Compute local covariance surface variation sigma = lambda_0 / sum(lambda)."""
    n_verts = len(vertices)
    if n_verts < 4:
        return np.zeros(n_verts, dtype=np.float64)

    k = min(16, n_verts)
    tree = cKDTree(vertices)
    _, nn_indices = tree.query(vertices, k=k)

    # Vectorized local covariance across all vertices
    neighbors = vertices[nn_indices]  # (V, k, 3)
    centered = neighbors - np.mean(neighbors, axis=1, keepdims=True)
    cov = np.einsum("vki,vkj->vij", centered, centered) / float(k)
    eigvals = np.linalg.eigvalsh(cov)  # ascending: (V, 3)
    eigvals = np.maximum(eigvals, 0.0)
    denom = np.sum(eigvals, axis=1) + 1e-12
    return eigvals[:, 0] / denom


def _compute_boundary_loops(tm: trimesh.Trimesh) -> tuple[int, list[np.ndarray]]:
    """Extract connected open boundary vertex loops without requiring networkx."""
    if len(tm.faces) == 0:
        return 0, []

    unique_edges, counts = np.unique(tm.edges_sorted, axis=0, return_counts=True)
    boundary_edges = unique_edges[counts == 1]
    if len(boundary_edges) == 0:
        return 0, []

    adj: dict[int, list[int]] = defaultdict(list)
    for u, v in boundary_edges:
        ui, vi = int(u), int(v)
        adj[ui].append(vi)
        adj[vi].append(ui)

    visited: set[int] = set()
    loops: list[np.ndarray] = []
    for start in adj:
        if start in visited:
            continue
        ordered: list[int] = []
        queue = deque([start])
        visited.add(start)
        while queue:
            curr = queue.popleft()
            ordered.append(curr)
            for nxt in adj[curr]:
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        loops.append(np.array(ordered, dtype=np.int64))

    return int(len(boundary_edges)), loops


@dataclass
class MeshAnalysisContext:
    """Read-only geometric representation and exclusive face-assignment state."""

    tm: trimesh.Trimesh
    vertices: np.ndarray
    faces: np.ndarray
    face_centroids: np.ndarray
    face_normals: np.ndarray
    face_areas: np.ndarray
    total_area: float
    bounding_box: BoundingBoxStats
    diagonal: float
    median_edge_length: float
    vertex_surface_variation: np.ndarray
    face_surface_variation: np.ndarray
    face_adjacency: np.ndarray
    face_adjacency_angles_deg: np.ndarray
    face_adjacency_map: dict[int, list[int]]
    face_edge_dihedral_map: dict[tuple[int, int], float]
    boundary_edge_count: int
    boundary_loops: list[np.ndarray]
    is_watertight: bool
    options: FeatureRecognitionOptions
    plane_dist_threshold: float
    cylinder_dist_threshold: float
    assigned_faces: np.ndarray
    face_region_ids: list[str | None]
    regions: list[MeshRegionSegment] = field(default_factory=list)
    features: list[DetectedFeature] = field(default_factory=list)
    region_counter: int = 0

    def next_region_id(self) -> str:
        self.region_counter += 1
        return f"region_{self.region_counter:04d}"

    def unassigned_face_indices(self) -> np.ndarray:
        return np.flatnonzero(~self.assigned_faces)

    def claim_faces(self, face_indices: np.ndarray, region_id: str) -> np.ndarray:
        """Exclusively assign unclaimed faces to a region_id."""
        unclaimed = face_indices[~self.assigned_faces[face_indices]]
        self.assigned_faces[unclaimed] = True
        for fi in unclaimed:
            self.face_region_ids[int(fi)] = region_id
        return unclaimed

    def build_region_segment(
        self,
        region_id: str,
        face_indices: np.ndarray,
        region_kind: str,
        evidence_classification: str,
        assigned_feature_id=None,
        uncertain: bool = False,
        notes: list[str] | None = None,
    ) -> MeshRegionSegment:
        """Create a MeshRegionSegment summarizing geometry of the specified faces."""
        face_verts = np.unique(self.faces[face_indices].ravel())
        pts = self.vertices[face_verts]
        bbox = compute_bounding_box_from_points(pts)
        area = float(np.sum(self.face_areas[face_indices]))
        mean_var = float(np.mean(self.face_surface_variation[face_indices]))

        face_set = set(int(i) for i in face_indices)
        boundary_pairs = 0
        sharp_boundary_pairs = 0
        for fi in face_indices:
            f_int = int(fi)
            for nb in self.face_adjacency_map.get(f_int, ()):
                if nb not in face_set:
                    boundary_pairs += 1
                    key = (min(f_int, nb), max(f_int, nb))
                    if self.face_edge_dihedral_map.get(key, 0.0) >= 25.0:
                        sharp_boundary_pairs += 1

        sharp_ratio = (
            float(sharp_boundary_pairs / boundary_pairs) if boundary_pairs > 0 else 0.0
        )

        return MeshRegionSegment(
            region_id=region_id,
            region_kind=region_kind,
            evidence_classification=evidence_classification,
            assigned_feature_id=assigned_feature_id,
            face_count=int(len(face_indices)),
            vertex_count=int(len(face_verts)),
            surface_area=area,
            bounding_box=bbox,
            mean_surface_variation=mean_var,
            sharp_boundary_ratio=round(sharp_ratio, 4),
            neighbor_region_ids=[],
            face_indices_sample=[int(i) for i in face_indices[:64]],
            uncertain=uncertain,
            notes=notes or [],
        )


def build_mesh_analysis_context(
    mesh_path: Path,
    options: FeatureRecognitionOptions,
) -> MeshAnalysisContext:
    """Load a reconstructed mesh read-only and precompute geometric properties."""
    o3d_mesh = o3d.io.read_triangle_mesh(str(mesh_path))
    if o3d_mesh is None or len(o3d_mesh.vertices) < 3 or len(o3d_mesh.triangles) < 1:
        raise ValueError("Source mesh is empty or invalid for feature recognition.")

    vertices = np.asarray(o3d_mesh.vertices, dtype=np.float64)
    faces = np.asarray(o3d_mesh.triangles, dtype=np.int64)
    if not np.all(np.isfinite(vertices)):
        raise ValueError("Source mesh contains non-finite vertex coordinates.")

    tm = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    face_centroids = np.mean(vertices[faces], axis=1)
    face_normals = np.asarray(tm.face_normals, dtype=np.float64)
    norms = np.linalg.norm(face_normals, axis=1, keepdims=True)
    face_normals = np.divide(
        face_normals,
        np.maximum(norms, 1e-12),
        out=np.zeros_like(face_normals),
        where=norms > 0,
    )
    face_areas = np.asarray(tm.area_faces, dtype=np.float64)
    total_area = float(np.sum(face_areas))
    if total_area <= 0.0:
        raise ValueError("Source mesh has zero total surface area.")

    bbox = compute_bounding_box_from_points(vertices)
    diagonal = float(np.linalg.norm(np.asarray(bbox.extent, dtype=np.float64)))

    edge_lengths = np.asarray(tm.edges_unique_length, dtype=np.float64)
    positive_edges = edge_lengths[edge_lengths > 0.0]
    median_edge = float(np.median(positive_edges)) if len(positive_edges) > 0 else max(diagonal * 0.01, 1e-4)

    vert_var = _compute_vertex_surface_variation(vertices)
    face_var = np.mean(vert_var[faces], axis=1)

    face_adj = np.asarray(tm.face_adjacency, dtype=np.int64)
    face_adj_angles = np.degrees(np.asarray(tm.face_adjacency_angles, dtype=np.float64))

    adj_map: dict[int, list[int]] = defaultdict(list)
    dihedral_map: dict[tuple[int, int], float] = {}
    for idx, (f0, f1) in enumerate(face_adj):
        a, b = int(f0), int(f1)
        adj_map[a].append(b)
        adj_map[b].append(a)
        dihedral_map[(min(a, b), max(a, b))] = float(face_adj_angles[idx])

    boundary_edge_count, boundary_loops = _compute_boundary_loops(tm)
    is_watertight = bool(tm.is_watertight and o3d_mesh.is_watertight())

    plane_thresh = (
        options.plane_distance_threshold
        if options.plane_distance_threshold is not None
        else max(diagonal * 0.0035, 1e-4)
    )
    cyl_thresh = (
        options.cylinder_distance_threshold
        if options.cylinder_distance_threshold is not None
        else max(diagonal * 0.008, 1e-4)
    )

    n_faces = len(faces)
    return MeshAnalysisContext(
        tm=tm,
        vertices=vertices,
        faces=faces,
        face_centroids=face_centroids,
        face_normals=face_normals,
        face_areas=face_areas,
        total_area=total_area,
        bounding_box=bbox,
        diagonal=diagonal,
        median_edge_length=median_edge,
        vertex_surface_variation=vert_var,
        face_surface_variation=face_var,
        face_adjacency=face_adj,
        face_adjacency_angles_deg=face_adj_angles,
        face_adjacency_map=adj_map,
        face_edge_dihedral_map=dihedral_map,
        boundary_edge_count=boundary_edge_count,
        boundary_loops=boundary_loops,
        is_watertight=is_watertight,
        options=options,
        plane_dist_threshold=plane_thresh,
        cylinder_dist_threshold=cyl_thresh,
        assigned_faces=np.zeros(n_faces, dtype=bool),
        face_region_ids=[None] * n_faces,
    )


class FeatureDetector(ABC):
    """Modular base class for geometric feature detectors."""

    detector_name: str

    @abstractmethod
    def detect(self, ctx: MeshAnalysisContext) -> None:
        """Analyze unassigned or linked regions in ctx and append detected features."""
