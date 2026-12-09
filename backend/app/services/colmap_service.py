"""COLMAP Structure-from-Motion availability check, execution, and output validation."""

from collections.abc import Callable
import logging
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess

from ..core.config import Settings
from ..schemas.reconstruction import ColmapStatusResponse, ReconstructionSummary
from .storage_service import ColmapJobPaths, ensure_within_base

logger = logging.getLogger(__name__)

_COLMAP_VERSION_RE = re.compile(r"COLMAP\s+([0-9]+(?:\.[0-9]+)*(?:-[^\s]+)?)", re.IGNORECASE)


class ColmapPipelineError(RuntimeError):
    """Raised when COLMAP is missing, fails, times out, or produces invalid output."""


def resolve_colmap_executable(executable_config: str) -> str | None:
    """Resolve configured COLMAP executable path via PATH or explicit filesystem path."""
    candidate = executable_config.strip()
    if not candidate:
        return None

    direct = Path(candidate)
    if direct.is_file():
        return str(direct.resolve())
    return shutil.which(candidate)


def build_colmap_command(resolved_exe: str, subargs: list[str]) -> list[str]:
    """Build a safe subprocess argument list, wrapping Windows .bat/.cmd launchers via cmd.exe."""
    if os.name == "nt" and resolved_exe.lower().endswith((".bat", ".cmd")):
        comspec = os.environ.get("COMSPEC", "cmd.exe")
        return [comspec, "/d", "/c", resolved_exe, *subargs]
    return [resolved_exe, *subargs]


def check_colmap_status(settings: Settings) -> ColmapStatusResponse:
    """Check whether COLMAP is installed and query its version safely."""
    exe_label = Path(settings.colmap_executable).name or settings.colmap_executable
    resolved = resolve_colmap_executable(settings.colmap_executable)
    if resolved is None:
        return ColmapStatusResponse(
            available=False,
            executable=exe_label,
            version=None,
            gpu_enabled=settings.colmap_use_gpu,
            detail=(
                "COLMAP executable is not available on PATH or at the configured path. "
                "Install COLMAP and configure COLMAP_EXECUTABLE to run reconstructions."
            ),
        )

    try:
        completed = subprocess.run(
            build_colmap_command(resolved, ["-h"]),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Failed invoking COLMAP executable '%s': %s", exe_label, exc)
        return ColmapStatusResponse(
            available=False,
            executable=exe_label,
            version=None,
            gpu_enabled=settings.colmap_use_gpu,
            detail="COLMAP executable was found but could not be executed.",
        )

    combined_output = f"{completed.stdout}\n{completed.stderr}"
    match = _COLMAP_VERSION_RE.search(combined_output)
    version = match.group(1) if match else None
    is_available = completed.returncode == 0 or version is not None

    return ColmapStatusResponse(
        available=is_available,
        executable=exe_label,
        version=version,
        gpu_enabled=settings.colmap_use_gpu,
        detail=(
            f"COLMAP {version or 'executable'} is ready."
            if is_available
            else f"COLMAP returned non-zero status ({completed.returncode}) during check."
        ),
    )


def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
    """Terminate a timed-out COLMAP process and any child processes spawned by a batch launcher."""
    pid = getattr(process, "pid", None)
    if os.name == "nt" and isinstance(pid, int) and pid > 0:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            check=False,
        )
    process.kill()
    process.communicate()


def _run_colmap_stage(
    args: list[str],
    stage_name: str,
    log_file: Path,
    timeout_seconds: int,
) -> None:
    """Run a single COLMAP CLI stage with timeout, process cleanup, and log capture."""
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
        raise ColmapPipelineError(
            f"COLMAP stage '{stage_name}' timed out after {timeout_seconds} seconds."
        ) from exc
    except OSError as exc:
        raise ColmapPipelineError(
            f"Failed to start COLMAP stage '{stage_name}': {exc}"
        ) from exc

    log_content = (
        f"=== STAGE: {stage_name} (exit={process.returncode}) ===\n"
        f"--- STDOUT ---\n{stdout or ''}\n"
        f"--- STDERR ---\n{stderr or ''}\n"
    )
    log_file.write_text(log_content, encoding="utf-8")

    if process.returncode != 0:
        err_lines = [line.strip() for line in (stderr or stdout or "").splitlines() if line.strip()]
        snippet = err_lines[-1][:240] if err_lines else f"exit code {process.returncode}"
        raise ColmapPipelineError(
            f"COLMAP stage '{stage_name}' failed ({snippet})."
        )


def _count_binary_elements(bin_path: Path) -> int:
    """Read the leading uint64 element count from a COLMAP binary model file."""
    with bin_path.open("rb") as handle:
        raw = handle.read(8)
    if len(raw) < 8:
        raise ColmapPipelineError(f"Corrupted COLMAP binary model file: {bin_path.name}")
    return int(struct.unpack("<Q", raw)[0])


def _count_text_records(txt_path: Path, lines_per_entry: int = 1) -> int:
    """Count non-comment entries in a COLMAP text model file."""
    count = 0
    with txt_path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                count += 1
    return count // lines_per_entry


def validate_sparse_reconstruction(
    sparse_dir: Path,
    sparse_relative_path: str,
) -> ReconstructionSummary:
    """Validate COLMAP sparse output submodels and extract summary statistics."""
    if not sparse_dir.is_dir():
        raise ColmapPipelineError("COLMAP sparse output directory was not created.")

    submodels = sorted(
        (p for p in sparse_dir.iterdir() if p.is_dir()),
        key=lambda p: (0 if p.name.isdigit() else 1, int(p.name) if p.name.isdigit() else p.name),
    )
    if not submodels:
        raise ColmapPipelineError("COLMAP completed without producing any sparse model.")

    best_summary: ReconstructionSummary | None = None
    for submodel in submodels:
        safe_submodel = ensure_within_base(submodel, sparse_dir)
        bin_files = ("cameras.bin", "images.bin", "points3D.bin")
        txt_files = ("cameras.txt", "images.txt", "points3D.txt")

        has_bin = all((safe_submodel / name).is_file() for name in bin_files)
        has_txt = all((safe_submodel / name).is_file() for name in txt_files)

        if has_bin:
            num_cameras = _count_binary_elements(safe_submodel / "cameras.bin")
            num_images = _count_binary_elements(safe_submodel / "images.bin")
            num_points = _count_binary_elements(safe_submodel / "points3D.bin")
            model_format = "binary"
            files_present = list(bin_files)
        elif has_txt:
            num_cameras = _count_text_records(safe_submodel / "cameras.txt", 1)
            num_images = _count_text_records(safe_submodel / "images.txt", 2)
            num_points = _count_text_records(safe_submodel / "points3D.txt", 1)
            model_format = "text"
            files_present = list(txt_files)
        else:
            continue

        if num_cameras < 1 or num_images < 2 or num_points < 1:
            continue

        candidate = ReconstructionSummary(
            engine="colmap",
            engine_kind="traditional_sfm",
            output_representation="sparse_point_cloud",
            coordinate_frame="sfm_arbitrary_scale",
            scale_calibrated=False,
            model_name=safe_submodel.name,
            format=model_format,
            num_cameras=num_cameras,
            num_registered_images=num_images,
            num_sparse_points=num_points,
            sparse_model_relative_path=f"{sparse_relative_path}/{safe_submodel.name}",
            files_present=files_present,
        )
        if best_summary is None or candidate.num_registered_images > best_summary.num_registered_images:
            best_summary = candidate

    if best_summary is None:
        raise ColmapPipelineError(
            "COLMAP output did not contain a valid sparse model with registered images and 3D points."
        )

    return best_summary


def run_colmap_sfm_pipeline(
    settings: Settings,
    job_paths: ColmapJobPaths,
    on_stage: Callable[[str], None] | None = None,
) -> ReconstructionSummary:
    """Execute COLMAP feature extraction, exhaustive matching, and sparse mapping."""
    resolved_exe = resolve_colmap_executable(settings.colmap_executable)
    if resolved_exe is None:
        raise ColmapPipelineError(
            "COLMAP executable is unavailable. Install COLMAP or set COLMAP_EXECUTABLE."
        )

    gpu_flag = "1" if settings.colmap_use_gpu else "0"
    threads = str(settings.colmap_num_threads)

    stages: list[tuple[str, list[str]]] = [
        (
            "feature_extraction",
            build_colmap_command(
                resolved_exe,
                [
                    "feature_extractor",
                    "--database_path",
                    str(job_paths.database_file),
                    "--image_path",
                    str(job_paths.images),
                    "--FeatureExtraction.use_gpu",
                    gpu_flag,
                    "--FeatureExtraction.num_threads",
                    threads,
                ],
            ),
        ),
        (
            "feature_matching",
            build_colmap_command(
                resolved_exe,
                [
                    "exhaustive_matcher",
                    "--database_path",
                    str(job_paths.database_file),
                    "--FeatureMatching.use_gpu",
                    gpu_flag,
                    "--FeatureMatching.num_threads",
                    threads,
                ],
            ),
        ),
        (
            "sparse_reconstruction",
            build_colmap_command(
                resolved_exe,
                [
                    "mapper",
                    "--database_path",
                    str(job_paths.database_file),
                    "--image_path",
                    str(job_paths.images),
                    "--output_path",
                    str(job_paths.sparse),
                    "--Mapper.num_threads",
                    threads,
                ],
            ),
        ),
    ]

    for stage_name, command in stages:
        if on_stage is not None:
            on_stage(stage_name)
        log_path = ensure_within_base(job_paths.logs / f"{stage_name}.log", job_paths.logs)
        _run_colmap_stage(
            args=command,
            stage_name=stage_name,
            log_file=log_path,
            timeout_seconds=settings.colmap_process_timeout_seconds,
        )

    return validate_sparse_reconstruction(
        sparse_dir=job_paths.sparse,
        sparse_relative_path=job_paths.sparse_relative_path,
    )
