"""Abstract interface and shared normal helper for modular mesh reconstruction engines."""

from abc import ABC, abstractmethod

import numpy as np
import open3d as o3d

from ...schemas.mesh import MeshAlgorithm, MeshReconstructionOptions


def ensure_point_cloud_normals(
    pcd: o3d.geometry.PointCloud,
    median_spacing: float,
) -> tuple[o3d.geometry.PointCloud, bool]:
    """Ensure normals exist on the point cloud without distorting point coordinates."""
    if pcd.has_normals() and len(pcd.normals) == len(pcd.points):
        return pcd, False

    working = o3d.geometry.PointCloud(pcd)
    search_radius = max(median_spacing * 4.0, 1e-3)
    working.estimate_normals(
        search_param=o3d.geometry.KDTreeSearchParamHybrid(
            radius=search_radius,
            max_nn=30,
        )
    )
    working.normalize_normals()

    if len(working.points) >= 4:
        k = min(10, len(working.points) - 1)
        try:
            if k >= 3:
                working.orient_normals_consistent_tangent_plane(k)
            else:
                raise RuntimeError("Insufficient points for consistent tangent plane.")
        except RuntimeError:
            aabb = working.get_axis_aligned_bounding_box()
            max_extent = float(np.max(aabb.get_extent()))
            camera_loc = np.asarray(aabb.get_center(), dtype=np.float64) + np.array(
                [0.0, 0.0, max_extent + 1.0], dtype=np.float64
            )
            working.orient_normals_towards_camera_location(camera_location=camera_loc)

    return working, True


class MeshReconstructionEngine(ABC):
    """Base contract for pluggable surface reconstruction algorithms."""

    algorithm_id: MeshAlgorithm
    extrapolates_gaps: bool
    requires_normals: bool
    description: str

    @abstractmethod
    def reconstruct(
        self,
        pcd: o3d.geometry.PointCloud,
        options: MeshReconstructionOptions,
        median_spacing: float,
    ) -> tuple[o3d.geometry.TriangleMesh, dict]:
        """Reconstruct a triangle mesh from a point cloud and return (mesh, params_used)."""
