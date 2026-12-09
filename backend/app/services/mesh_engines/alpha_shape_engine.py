"""Alpha Shape surface reconstruction engine."""

import open3d as o3d

from ...schemas.mesh import MeshAlgorithm, MeshReconstructionOptions
from .base import MeshReconstructionEngine


class AlphaShapeMeshEngine(MeshReconstructionEngine):
    """Delaunay Alpha Shape reconstruction without requiring point normals."""

    algorithm_id: MeshAlgorithm = "alpha_shape"
    extrapolates_gaps: bool = False
    requires_normals: bool = False
    description: str = (
        "Alpha Shape triangulation connecting measured vertices within an alpha radius."
    )

    def reconstruct(
        self,
        pcd: o3d.geometry.PointCloud,
        options: MeshReconstructionOptions,
        median_spacing: float,
    ) -> tuple[o3d.geometry.TriangleMesh, dict]:
        if options.alpha is not None:
            alpha = float(options.alpha)
            auto_alpha = False
        else:
            alpha = round(max(median_spacing * 2.5, 1e-4), 6)
            auto_alpha = True

        mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_alpha_shape(pcd, alpha)
        params_used = {
            "alpha": alpha,
            "alpha_auto_computed": auto_alpha,
        }
        return mesh, params_used
