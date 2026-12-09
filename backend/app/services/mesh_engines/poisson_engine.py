"""Screened Poisson surface reconstruction engine with density-quantile trimming."""

import numpy as np
import open3d as o3d

from ...schemas.mesh import MeshAlgorithm, MeshReconstructionOptions
from .base import MeshReconstructionEngine, ensure_point_cloud_normals


class PoissonMeshEngine(MeshReconstructionEngine):
    """Screened Poisson mesher suitable for smooth, organic, and closed surfaces."""

    algorithm_id: MeshAlgorithm = "poisson"
    extrapolates_gaps: bool = True
    requires_normals: bool = True
    description: str = (
        "Screened Poisson surface reconstruction with optional low-density skirt trimming."
    )

    def reconstruct(
        self,
        pcd: o3d.geometry.PointCloud,
        options: MeshReconstructionOptions,
        median_spacing: float,
    ) -> tuple[o3d.geometry.TriangleMesh, dict]:
        working_pcd, auto_normals = ensure_point_cloud_normals(pcd, median_spacing)
        mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
            working_pcd,
            depth=options.poisson_depth,
            scale=options.poisson_scale,
            linear_fit=False,
        )

        densities_arr = np.asarray(densities)
        trimmed_vertices = 0
        trim_q = options.poisson_density_trim_quantile
        if trim_q is not None and trim_q > 0.0 and len(densities_arr) > 0:
            threshold = float(np.quantile(densities_arr, trim_q))
            mask = densities_arr < threshold
            trimmed_vertices = int(np.sum(mask))
            if 0 < trimmed_vertices < len(densities_arr):
                mesh.remove_vertices_by_mask(mask)

        params_used = {
            "depth": options.poisson_depth,
            "scale": options.poisson_scale,
            "density_trim_quantile": trim_q,
            "trimmed_low_density_vertices": trimmed_vertices,
            "normals_auto_estimated": auto_normals,
        }
        return mesh, params_used
