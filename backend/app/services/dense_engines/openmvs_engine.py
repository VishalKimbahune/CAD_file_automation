"""CPU-capable OpenMVS dense point-cloud reconstruction adapter."""

from collections.abc import Callable
from pathlib import Path
import shutil
import subprocess

from ...core.config import Settings
from ...schemas.dense import DenseEngineCapability, DenseReconstructionOptions
from ..colmap_service import build_colmap_command, resolve_colmap_executable
from ..storage_service import DenseJobPaths, ensure_within_base
from .base import DenseMvsEngine, DenseMvsError, run_colmap_undistortion_stage, run_dense_stage_subprocess


def _resolve_openmvs_tool(bin_dir: str | None, name: str) -> str | None:
    if bin_dir:
        base = Path(bin_dir)
        for suffix in (".exe", ""):
            candidate = base / f"{name}{suffix}"
            if candidate.is_file():
                return str(candidate.resolve())
    return shutil.which(name)


def _probe_openmvs_version(exe_path: str) -> str | None:
    try:
        completed = subprocess.run(
            [exe_path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        text = (completed.stdout or completed.stderr or "").strip().splitlines()
        return text[0][:60] if text else None
    except (OSError, subprocess.SubprocessError):
        return None


class OpenMvsDenseEngine(DenseMvsEngine):
    """Modular OpenMVS CPU-capable MVS engine (InterfaceCOLMAP + DensifyPointCloud)."""

    engine_id = "openmvs"
    display_name = "OpenMVS (CPU-Capable DensifyPointCloud)"

    def check_capabilities(self, settings: Settings) -> DenseEngineCapability:
        colmap_exe = resolve_colmap_executable(settings.colmap_executable)
        iface = _resolve_openmvs_tool(settings.openmvs_bin_dir, "InterfaceCOLMAP")
        densify = _resolve_openmvs_tool(settings.openmvs_bin_dir, "DensifyPointCloud")

        available = bool(colmap_exe and iface and densify)
        version = _probe_openmvs_version(densify) if densify else None

        limitations: list[str] = []
        install_reqs: list[str] = []
        if not colmap_exe:
            limitations.append("COLMAP image_undistorter is required to prepare undistorted inputs.")
        if not iface or not densify:
            limitations.append(
                "OpenMVS binaries (InterfaceCOLMAP, DensifyPointCloud) are not installed."
            )
            install_reqs = [
                "Install OpenMVS Windows binaries (InterfaceCOLMAP.exe, DensifyPointCloud.exe) under D:\\Tools\\OpenMVS.",
                "Set OPENMVS_BIN_DIR=D:\\Tools\\OpenMVS in .env (runs CPU-only PatchMatch without CUDA; requires 8+ GB RAM for typical image sets).",
            ]

        detail = (
            f"OpenMVS {version or ''} CPU dense pipeline is ready."
            if available
            else "OpenMVS CPU-capable MVS binaries are not installed on this system."
        )

        return DenseEngineCapability(
            engine_id=self.engine_id,
            display_name=self.display_name,
            available=available,
            can_run_dense=available,
            version=version,
            cuda_built=False,
            cpu_capable=True,
            requires_gpu=False,
            supports_undistortion=bool(colmap_exe),
            supports_depth_estimation=available,
            supports_fusion=available,
            detail=detail,
            limitations=limitations,
            installation_requirements=install_reqs,
        )

    def run_dense(
        self,
        settings: Settings,
        job_paths: DenseJobPaths,
        sparse_images_dir: Path,
        sparse_model_dir: Path,
        options: DenseReconstructionOptions,
        on_stage: Callable[[str], None] | None = None,
    ) -> tuple[Path, str | None]:
        caps = self.check_capabilities(settings)
        if not caps.can_run_dense:
            raise DenseMvsError(caps.detail)

        colmap_exe = resolve_colmap_executable(settings.colmap_executable)
        iface = _resolve_openmvs_tool(settings.openmvs_bin_dir, "InterfaceCOLMAP")
        densify = _resolve_openmvs_tool(settings.openmvs_bin_dir, "DensifyPointCloud")
        if not colmap_exe or not iface or not densify:
            raise DenseMvsError("OpenMVS prerequisites are incomplete.")

        if on_stage is not None:
            on_stage("undistorting")
        run_colmap_undistortion_stage(
            colmap_exe=colmap_exe,
            build_cmd_fn=build_colmap_command,
            sparse_images_dir=sparse_images_dir,
            sparse_model_dir=sparse_model_dir,
            job_paths=job_paths,
            max_image_size=options.max_image_size,
            timeout_seconds=settings.dense_process_timeout_seconds,
        )

        mvs_scene = ensure_within_base(job_paths.undistorted_dir / "scene.mvs", job_paths.undistorted_dir)
        mvs_dense = ensure_within_base(job_paths.undistorted_dir / "scene_dense.mvs", job_paths.undistorted_dir)

        if on_stage is not None:
            on_stage("depth_estimation")
        iface_log = ensure_within_base(job_paths.logs / "interface_colmap.log", job_paths.logs)
        run_dense_stage_subprocess(
            args=[
                iface,
                "--working-folder",
                str(job_paths.undistorted_dir),
                "--input-file",
                str(job_paths.undistorted_dir),
                "--output-file",
                str(mvs_scene),
            ],
            stage_name="depth_estimation",
            log_file=iface_log,
            timeout_seconds=settings.dense_process_timeout_seconds,
        )

        if on_stage is not None:
            on_stage("fusion")
        densify_log = ensure_within_base(job_paths.logs / "densify_pointcloud.log", job_paths.logs)
        run_dense_stage_subprocess(
            args=[
                densify,
                "--working-folder",
                str(job_paths.undistorted_dir),
                "--input-file",
                str(mvs_scene),
                "--output-file",
                str(mvs_dense),
                "--max-threads",
                str(settings.colmap_num_threads),
            ],
            stage_name="fusion",
            log_file=densify_log,
            timeout_seconds=settings.dense_process_timeout_seconds,
        )

        produced_ply = ensure_within_base(
            job_paths.undistorted_dir / "scene_dense.ply", job_paths.undistorted_dir
        )
        if not produced_ply.is_file():
            raise DenseMvsError("OpenMVS DensifyPointCloud finished without creating scene_dense.ply.")

        shutil.copy2(produced_ply, job_paths.output_ply_file)
        return job_paths.output_ply_file, caps.version
