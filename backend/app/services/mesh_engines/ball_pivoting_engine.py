"""Ball Pivoting surface reconstruction engine preserving measured point positions."""

import open3d as o3d

from ...schemas.mesh import MeshAlgorithm, MeshReconstructionOptions
from .base import MeshReconstructionEngine, ensure_point_cloud_normals


class BallPivotingMeshEngine(MeshReconstructionEngine):
    """Interpolatory Ball Pivoting Algorithm (BPA) without extrapolating across large gaps."""

    algorithm_id: MeshAlgorithm = "ball_pivoting"
    extrapolates_gaps: bool = False
    requires_normals: bool = True
    description: str = (
        "Multi-radius Ball Pivoting reconstruction that preserves sharp boundaries and open holes."
    )

    def reconstruct(
        self,
        pcd: o3d.geometry.PointCloud,
        options: MeshReconstructionOptions,
        median_spacing: float,
    ) -> tuple[o3d.geometry.TriangleMesh, dict]:
        working_pcd, auto_normals = ensure_point_cloud_normals(pcd, median_spacing)

        if options.ball_pivoting_radii is not None:
            radii = list(options.ball_pivoting_radii)
            auto_radii = False
        else:
            base = max(median_spacing, 1e-4)
            radii = [round(base * 1.5, 6), round(base * 3.0, 6), round(base * 6.0, 6)]
            auto_radii = True

        mesh = o3d.geometry.TriangleMesh.create_from_point_cloud_ball_pivoting(
            working_pcd,
            o3d.utility.DoubleVector(radii),
        )
        params_used = {
            "radii": radii,
            "radii_auto_computed": auto_radii,
            "normals_auto_estimated": auto_normals,
        }
        return mesh, params_used
