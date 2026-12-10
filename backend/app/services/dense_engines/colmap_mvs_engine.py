"""COLMAP Multi-View Stereo (MVS) dense reconstruction engine adapter."""

from collections.abc import Callable
from pathlib import Path
import re
import subprocess

from ...core.config import Settings
from ...schemas.dense import DenseEngineCapability, DenseReconstructionOptions
from ..colmap_service import build_colmap_command, resolve_colmap_executable
from ..storage_service import DenseJobPaths, ensure_within_base
from .base import DenseMvsEngine, DenseMvsError, run_colmap_undistortion_stage, run_dense_stage_subprocess

_COLMAP_VERSION_RE = re.compile(r"COLMAP\s+([0-9]+(?:\.[0-9]+)*(?:-[^\s]+)?)", re.IGNORECASE)


def _probe_subcommand(resolved_exe: str, subcommand: str) -> tuple[bool, str]:
    """Run `<colmap> <subcommand> -h` safely and return (ok, combined_output)."""
    try:
        completed = subprocess.run(
            build_colmap_command(resolved_exe, [subcommand, "-h"]),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)

    combined = f"{completed.stdout or ''}\n{completed.stderr or ''}"
    ok = completed.returncode == 0 or "--help" in combined or "COLMAP" in combined
    return ok, combined


class ColmapMvsDenseEngine(DenseMvsEngine):
    """COLMAP image_undistorter + patch_match_stereo + stereo_fusion MVS engine."""

    engine_id = "colmap_mvs"
    display_name = "COLMAP Dense MVS (PatchMatch Stereo)"

    def _effective_executable(self, settings: Settings) -> str:
        return (settings.colmap_dense_executable or settings.colmap_executable).strip()

    def check_capabilities(self, settings: Settings) -> DenseEngineCapability:
        configured = self._effective_executable(settings)
        resolved = resolve_colmap_executable(configured)
        if resolved is None:
            return DenseEngineCapability(
                engine_id=self.engine_id,
                display_name=self.display_name,
                available=False,
                can_run_dense=False,
                cuda_built=False,
                cpu_capable=False,
                requires_gpu=True,
                detail="COLMAP executable was not found for dense MVS.",
                limitations=["COLMAP binary is missing from configured path."],
                installation_requirements=[
                    "Install official COLMAP Windows CUDA release (colmap-x64-windows-cuda.zip) for NVIDIA GPUs.",
                    "Configure COLMAP_EXECUTABLE or COLMAP_DENSE_EXECUTABLE to point to COLMAP.bat.",
                ],
            )

        has_undistort, out_u = _probe_subcommand(resolved, "image_undistorter")
        has_pm, out_pm = _probe_subcommand(resolved, "patch_match_stereo")
        has_fusion, out_f = _probe_subcommand(resolved, "stereo_fusion")

        combined_banner = f"{out_u}\n{out_pm}\n{out_f}"
        ver_match = _COLMAP_VERSION_RE.search(combined_banner)
        version = ver_match.group(1) if ver_match else None

        no_cuda = "without gpu support" in combined_banner.lower()
        cuda_built = not no_cuda and has_pm

        limitations: list[str] = []
        install_reqs: list[str] = []
        if not has_undistort:
            limitations.append("COLMAP image_undistorter command failed help check.")
        if no_cuda:
            limitations.append(
                f"Installed COLMAP {version or ''} build is compiled 'without GPU support' (no-CUDA). "
                "patch_match_stereo requires CUDA and aborts at runtime on CPU-only Windows binaries."
            )
            install_reqs = [
                "Replace D:\\Tools\\COLMAP (no-CUDA) or set COLMAP_DENSE_EXECUTABLE to an official CUDA-enabled COLMAP build (colmap-x64-windows-cuda.zip, requires NVIDIA CUDA GPU).",
                "Alternatively, install OpenMVS (InterfaceCOLMAP + DensifyPointCloud) for CPU-capable dense MVS.",
            ]
        elif not has_pm:
            limitations.append("COLMAP patch_match_stereo command is unavailable.")

        can_run = bool(has_undistort and has_pm and has_fusion and cuda_built)
        detail = (
            f"COLMAP {version or ''} dense CUDA MVS is ready."
            if can_run
            else (
                f"COLMAP {version or ''} supports image_undistorter & stereo_fusion, "
                "but patch_match_stereo cannot execute on a no-CUDA CPU build."
            )
        )

        return DenseEngineCapability(
            engine_id=self.engine_id,
            display_name=self.display_name,
            available=bool(has_undistort),
            can_run_dense=can_run,
            version=version,
            cuda_built=cuda_built,
            cpu_capable=False,
            requires_gpu=True,
            supports_undistortion=has_undistort,
            supports_depth_estimation=can_run,
            supports_fusion=has_fusion,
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

        resolved_exe = resolve_colmap_executable(self._effective_executable(settings))
        if resolved_exe is None:
            raise DenseMvsError("COLMAP dense executable could not be resolved.")

        if on_stage is not None:
            on_stage("undistorting")
        run_colmap_undistortion_stage(
            colmap_exe=resolved_exe,
            build_cmd_fn=build_colmap_command,
            sparse_images_dir=sparse_images_dir,
            sparse_model_dir=sparse_model_dir,
            job_paths=job_paths,
            max_image_size=options.max_image_size,
            timeout_seconds=settings.dense_process_timeout_seconds,
        )

        if on_stage is not None:
            on_stage("depth_estimation")
        pm_log = ensure_within_base(job_paths.logs / "depth_estimation.log", job_paths.logs)
        pm_cmd = build_colmap_command(
            resolved_exe,
            [
                "patch_match_stereo",
                "--workspace_path",
                str(job_paths.undistorted_dir),
                "--workspace_format",
                "COLMAP",
                "--PatchMatchStereo.max_image_size",
                str(options.max_image_size),
                "--PatchMatchStereo.window_radius",
                str(options.window_radius),
                "--PatchMatchStereo.num_samples",
                str(options.num_samples),
                "--PatchMatchStereo.geom_consistency",
                "true",
            ],
        )
        run_dense_stage_subprocess(
            args=pm_cmd,
            stage_name="depth_estimation",
            log_file=pm_log,
            timeout_seconds=settings.dense_process_timeout_seconds,
        )

        if on_stage is not None:
            on_stage("fusion")
        fusion_log = ensure_within_base(job_paths.logs / "fusion.log", job_paths.logs)
        fusion_cmd = build_colmap_command(
            resolved_exe,
            [
                "stereo_fusion",
                "--workspace_path",
                str(job_paths.undistorted_dir),
                "--workspace_format",
                "COLMAP",
                "--input_type",
                "geometric",
                "--output_type",
                "PLY",
                "--output_path",
                str(job_paths.output_ply_file),
                "--StereoFusion.num_threads",
                str(settings.colmap_num_threads),
                "--StereoFusion.min_num_pixels",
                str(options.fusion_min_num_pixels),
                "--StereoFusion.max_reproj_error",
                str(options.fusion_max_reproj_error),
                "--StereoFusion.max_depth_error",
                str(options.fusion_max_depth_error),
            ],
        )
        run_dense_stage_subprocess(
            args=fusion_cmd,
            stage_name="fusion",
            log_file=fusion_log,
            timeout_seconds=settings.dense_process_timeout_seconds,
        )

        return job_paths.output_ply_file, caps.version
