"""Base interface and safe subprocess utilities for modular dense MVS engines."""

from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path
import subprocess

from ...core.config import Settings
from ...schemas.dense import (
    DenseEngineCapability,
    DenseEngineId,
    DenseReconstructionOptions,
)
from ..colmap_service import _terminate_process_tree
from ..storage_service import DenseJobPaths, ensure_within_base


class DenseMvsError(RuntimeError):
    """Raised when a dense MVS stage fails, times out, or lacks required capabilities."""


def run_dense_stage_subprocess(
    args: list[str],
    stage_name: str,
    log_file: Path,
    timeout_seconds: int,
) -> None:
    """Execute a dense MVS CLI command cleanly with timeout cleanup and log capture."""
    process: subprocess.Popen[str] | None = None
    try:
        process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        stdout, stderr = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        if process is not None:
            _terminate_process_tree(process)
        raise DenseMvsError(
            f"Dense MVS stage '{stage_name}' timed out after {timeout_seconds} seconds."
        ) from exc
    except OSError as exc:
        raise DenseMvsError(
            f"Failed to start dense MVS stage '{stage_name}': {exc}"
        ) from exc

    log_body = (
        f"=== STAGE: {stage_name} (exit={process.returncode}) ===\n"
        f"--- STDOUT ---\n{stdout or ''}\n"
        f"--- STDERR ---\n{stderr or ''}\n"
    )
    log_file.write_text(log_body, encoding="utf-8")

    if process.returncode != 0:
        err_lines = [line.strip() for line in (stderr or stdout or "").splitlines() if line.strip()]
        snippet = err_lines[-1][:240] if err_lines else f"exit code {process.returncode}"
        raise DenseMvsError(f"Dense MVS stage '{stage_name}' failed ({snippet}).")


def run_colmap_undistortion_stage(
    colmap_exe: str,
    build_cmd_fn: Callable[[str, list[str]], list[str]],
    sparse_images_dir: Path,
    sparse_model_dir: Path,
    job_paths: DenseJobPaths,
    max_image_size: int,
    timeout_seconds: int,
) -> None:
    """Run COLMAP image_undistorter (CPU-capable) into job_paths.undistorted_dir."""
    log_path = ensure_within_base(job_paths.logs / "undistorting.log", job_paths.logs)
    cmd = build_cmd_fn(
        colmap_exe,
        [
            "image_undistorter",
            "--image_path",
            str(sparse_images_dir),
            "--input_path",
            str(sparse_model_dir),
            "--output_path",
            str(job_paths.undistorted_dir),
            "--output_type",
            "COLMAP",
            "--max_image_size",
            str(max_image_size),
        ],
    )
    run_dense_stage_subprocess(
        args=cmd,
        stage_name="undistorting",
        log_file=log_path,
        timeout_seconds=timeout_seconds,
    )


class DenseMvsEngine(ABC):
    """Common contract for pluggable Multi-View Stereo dense reconstruction engines."""

    engine_id: DenseEngineId
    display_name: str

    @abstractmethod
    def check_capabilities(self, settings: Settings) -> DenseEngineCapability:
        """Inspect installed binary capabilities, CUDA/CPU support, and limitations."""

    @abstractmethod
    def run_dense(
        self,
        settings: Settings,
        job_paths: DenseJobPaths,
        sparse_images_dir: Path,
        sparse_model_dir: Path,
        options: DenseReconstructionOptions,
        on_stage: Callable[[str], None] | None = None,
    ) -> tuple[Path, str | None]:
        """Run undistortion, MVS depth estimation, fusion, and return (ply_path, engine_version)."""
