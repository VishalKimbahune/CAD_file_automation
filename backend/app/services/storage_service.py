"""Safe local filesystem storage and atomic JSON helpers."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
from typing import TypeVar
from uuid import UUID

from fastapi import HTTPException, status

from ..core.config import Settings

T = TypeVar("T")


@dataclass(frozen=True)
class ProjectPaths:
    """Resolved filesystem paths for a single project's storage layout."""

    root: Path
    uploads: Path
    images: Path
    videos: Path
    metadata: Path
    project_meta_file: Path
    uploads_meta_file: Path
    reconstructions_meta_file: Path
    pointclouds_meta_file: Path
    meshes_meta_file: Path
    features_meta_file: Path
    dense_meta_file: Path


@dataclass(frozen=True)
class DenseJobPaths:
    """Resolved filesystem paths for a single dense MVS reconstruction job."""

    workspace: Path
    undistorted_dir: Path
    fused_dir: Path
    output_ply_file: Path
    logs: Path
    workspace_relative_path: str
    output_ply_relative_path: str


@dataclass(frozen=True)
class ColmapJobPaths:
    """Resolved filesystem paths for a single COLMAP reconstruction job."""

    workspace: Path
    images: Path
    database_file: Path
    sparse: Path
    logs: Path
    workspace_relative_path: str
    sparse_relative_path: str


@dataclass(frozen=True)
class PointCloudJobPaths:
    """Resolved filesystem paths for a single Open3D point-cloud processing job."""

    workspace: Path
    input_dir: Path
    output_dir: Path
    output_ply_file: Path
    workspace_relative_path: str
    output_relative_path: str


@dataclass(frozen=True)
class MeshJobPaths:
    """Resolved filesystem paths for a single mesh reconstruction and optimization job."""

    workspace: Path
    input_dir: Path
    output_dir: Path
    raw_mesh_ply_file: Path
    optimized_mesh_ply_file: Path
    preview_glb_file: Path
    workspace_relative_path: str
    raw_mesh_relative_path: str
    optimized_mesh_relative_path: str
    preview_glb_relative_path: str


@dataclass(frozen=True)
class FeatureJobPaths:
    """Resolved filesystem paths for a single feature recognition and segmentation job."""

    workspace: Path
    report_file: Path
    segmentation_file: Path
    workspace_relative_path: str
    report_relative_path: str
    segmentation_relative_path: str


def ensure_within_base(target: Path, base: Path) -> Path:
    """Ensure a resolved path stays strictly inside the allowed base directory."""
    resolved_base = base.resolve()
    resolved_target = target.resolve()
    if not resolved_target.is_relative_to(resolved_base):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage path requested.",
        )
    return resolved_target


def get_projects_root(settings: Settings) -> Path:
    """Return the resolved root directory containing all project directories."""
    storage_root = settings.resolved_storage_dir
    return ensure_within_base(storage_root / "projects", storage_root)


def get_project_paths(settings: Settings, project_id: UUID) -> ProjectPaths:
    """Compute and validate all storage paths for a given project UUID."""
    projects_root = get_projects_root(settings)
    project_root = ensure_within_base(projects_root / str(project_id), projects_root)
    uploads_dir = ensure_within_base(project_root / "uploads", project_root)
    images_dir = ensure_within_base(uploads_dir / "images", uploads_dir)
    videos_dir = ensure_within_base(uploads_dir / "videos", uploads_dir)
    metadata_dir = ensure_within_base(project_root / "metadata", project_root)

    return ProjectPaths(
        root=project_root,
        uploads=uploads_dir,
        images=images_dir,
        videos=videos_dir,
        metadata=metadata_dir,
        project_meta_file=ensure_within_base(metadata_dir / "project.json", metadata_dir),
        uploads_meta_file=ensure_within_base(metadata_dir / "uploads.json", metadata_dir),
        reconstructions_meta_file=ensure_within_base(
            metadata_dir / "reconstructions.json", metadata_dir
        ),
        pointclouds_meta_file=ensure_within_base(
            metadata_dir / "pointclouds.json", metadata_dir
        ),
        meshes_meta_file=ensure_within_base(
            metadata_dir / "meshes.json", metadata_dir
        ),
        features_meta_file=ensure_within_base(
            metadata_dir / "features.json", metadata_dir
        ),
        dense_meta_file=ensure_within_base(
            metadata_dir / "dense_reconstructions.json", metadata_dir
        ),
    )


def get_dense_job_paths(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> DenseJobPaths:
    """Compute and validate isolated workspace paths for a dense MVS job."""
    workspace_root = settings.resolved_dense_workspace_dir
    project_workspace = ensure_within_base(workspace_root / str(project_id), workspace_root)
    job_workspace = ensure_within_base(project_workspace / str(job_id), project_workspace)
    undistorted_dir = ensure_within_base(job_workspace / "undistorted", job_workspace)
    fused_dir = ensure_within_base(job_workspace / "fused", job_workspace)
    output_ply = ensure_within_base(fused_dir / "dense_points.ply", fused_dir)
    logs_dir = ensure_within_base(job_workspace / "logs", job_workspace)

    rel_base = f"{project_id}/{job_id}"
    return DenseJobPaths(
        workspace=job_workspace,
        undistorted_dir=undistorted_dir,
        fused_dir=fused_dir,
        output_ply_file=output_ply,
        logs=logs_dir,
        workspace_relative_path=rel_base,
        output_ply_relative_path=f"{rel_base}/fused/dense_points.ply",
    )


def ensure_dense_job_directories(paths: DenseJobPaths) -> None:
    """Create dense MVS workspace directories if they do not exist."""
    for directory in (paths.undistorted_dir, paths.fused_dir, paths.logs):
        directory.mkdir(parents=True, exist_ok=True)


def get_colmap_job_paths(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> ColmapJobPaths:
    """Compute and validate isolated COLMAP workspace paths for a reconstruction job."""
    workspace_root = settings.resolved_colmap_workspace_dir
    project_workspace = ensure_within_base(workspace_root / str(project_id), workspace_root)
    job_workspace = ensure_within_base(project_workspace / str(job_id), project_workspace)
    images_dir = ensure_within_base(job_workspace / "images", job_workspace)
    database_file = ensure_within_base(job_workspace / "database.db", job_workspace)
    sparse_dir = ensure_within_base(job_workspace / "sparse", job_workspace)
    logs_dir = ensure_within_base(job_workspace / "logs", job_workspace)

    rel_base = f"{project_id}/{job_id}"
    return ColmapJobPaths(
        workspace=job_workspace,
        images=images_dir,
        database_file=database_file,
        sparse=sparse_dir,
        logs=logs_dir,
        workspace_relative_path=rel_base,
        sparse_relative_path=f"{rel_base}/sparse",
    )


def ensure_colmap_job_directories(paths: ColmapJobPaths) -> None:
    """Create the COLMAP job workspace directories if they do not exist."""
    for directory in (paths.images, paths.sparse, paths.logs):
        directory.mkdir(parents=True, exist_ok=True)


def get_pointcloud_job_paths(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> PointCloudJobPaths:
    """Compute and validate isolated point-cloud processing paths for a project job."""
    workspace_root = settings.resolved_pointcloud_workspace_dir
    project_workspace = ensure_within_base(workspace_root / str(project_id), workspace_root)
    job_workspace = ensure_within_base(project_workspace / str(job_id), project_workspace)
    input_dir = ensure_within_base(job_workspace / "input", job_workspace)
    output_dir = ensure_within_base(job_workspace / "output", job_workspace)
    output_ply = ensure_within_base(output_dir / "processed.ply", output_dir)

    rel_base = f"{project_id}/{job_id}"
    return PointCloudJobPaths(
        workspace=job_workspace,
        input_dir=input_dir,
        output_dir=output_dir,
        output_ply_file=output_ply,
        workspace_relative_path=rel_base,
        output_relative_path=f"{rel_base}/output/processed.ply",
    )


def ensure_pointcloud_job_directories(paths: PointCloudJobPaths) -> None:
    """Create the point-cloud job workspace directories if they do not exist."""
    for directory in (paths.input_dir, paths.output_dir):
        directory.mkdir(parents=True, exist_ok=True)


def get_mesh_job_paths(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> MeshJobPaths:
    """Compute and validate isolated mesh reconstruction paths for a project job."""
    workspace_root = settings.resolved_mesh_workspace_dir
    project_workspace = ensure_within_base(workspace_root / str(project_id), workspace_root)
    job_workspace = ensure_within_base(project_workspace / str(job_id), project_workspace)
    input_dir = ensure_within_base(job_workspace / "input", job_workspace)
    output_dir = ensure_within_base(job_workspace / "output", job_workspace)
    raw_ply = ensure_within_base(output_dir / "raw_mesh.ply", output_dir)
    optimized_ply = ensure_within_base(output_dir / "optimized_mesh.ply", output_dir)
    preview_glb = ensure_within_base(output_dir / "preview.glb", output_dir)

    rel_base = f"{project_id}/{job_id}"
    return MeshJobPaths(
        workspace=job_workspace,
        input_dir=input_dir,
        output_dir=output_dir,
        raw_mesh_ply_file=raw_ply,
        optimized_mesh_ply_file=optimized_ply,
        preview_glb_file=preview_glb,
        workspace_relative_path=rel_base,
        raw_mesh_relative_path=f"{rel_base}/output/raw_mesh.ply",
        optimized_mesh_relative_path=f"{rel_base}/output/optimized_mesh.ply",
        preview_glb_relative_path=f"{rel_base}/output/preview.glb",
    )


def ensure_mesh_job_directories(paths: MeshJobPaths) -> None:
    """Create the mesh job workspace directories if they do not exist."""
    for directory in (paths.input_dir, paths.output_dir):
        directory.mkdir(parents=True, exist_ok=True)


def get_feature_job_paths(
    settings: Settings,
    project_id: UUID,
    job_id: UUID,
) -> FeatureJobPaths:
    """Compute and validate isolated geometry recognition output paths for a project job."""
    workspace_root = settings.resolved_geometry_workspace_dir
    project_workspace = ensure_within_base(workspace_root / str(project_id), workspace_root)
    job_workspace = ensure_within_base(project_workspace / str(job_id), project_workspace)
    report_file = ensure_within_base(job_workspace / "report.json", job_workspace)
    segmentation_file = ensure_within_base(job_workspace / "segmentation.json", job_workspace)

    rel_base = f"{project_id}/{job_id}"
    return FeatureJobPaths(
        workspace=job_workspace,
        report_file=report_file,
        segmentation_file=segmentation_file,
        workspace_relative_path=rel_base,
        report_relative_path=f"{rel_base}/report.json",
        segmentation_relative_path=f"{rel_base}/segmentation.json",
    )


def ensure_feature_job_directories(paths: FeatureJobPaths) -> None:
    """Create the geometry recognition job workspace directory if it does not exist."""
    paths.workspace.mkdir(parents=True, exist_ok=True)


def ensure_project_directories(paths: ProjectPaths) -> None:
    """Create the project directory hierarchy if it does not already exist."""
    for directory in (paths.images, paths.videos, paths.metadata):
        directory.mkdir(parents=True, exist_ok=True)


def atomic_write_json(path: Path, payload: object) -> None:
    """Safely write JSON via a temporary file in the same directory and atomic replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.stem}_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            json.dump(payload, tmp_file, indent=2)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def read_json_file(path: Path, default: T) -> T:
    """Read JSON file if it exists, otherwise return the provided default."""
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)
