"""Environment-based application configuration."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "CAD_file_automation"
    app_version: str = "0.1.0"
    app_description: str = (
        "Backend API for converting multiple images and videos of physical objects "
        "into 3D reconstructions and editable parametric CAD models with STEP export."
    )
    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"

    api_v1_prefix: str = "/api/v1"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000

    storage_dir: Path = Path("storage")
    max_upload_file_size_bytes: int = Field(default=100 * 1024 * 1024, ge=1)
    max_upload_files_per_request: int = Field(default=50, ge=1)
    upload_chunk_size_bytes: int = Field(default=1024 * 1024, ge=1024)

    # Hybrid reconstruction architecture settings (COLMAP primary, AI engines disabled by default)
    default_reconstruction_engine: Literal["colmap", "vggt", "pi3"] = "colmap"
    enable_vggt_engine: bool = False
    enable_pi3_engine: bool = False
    enable_sam2_segmentation: bool = False
    gpu_vram_budget_gb: float = Field(default=6.0, ge=1.0, le=64.0)
    allow_concurrent_gpu_models: bool = False

    # COLMAP Structure-from-Motion settings (CPU-only by default)
    colmap_executable: str = "colmap"
    colmap_workspace_dir: Path = Path("reconstruction/colmap")
    colmap_use_gpu: bool = False
    colmap_max_image_size: int = Field(default=1600, ge=128)
    colmap_video_frame_interval: float = Field(default=0.5, gt=0.0)
    colmap_max_video_frames: int = Field(default=55, ge=1)
    colmap_min_images: int = Field(default=3, ge=2)
    colmap_num_threads: int = Field(default=4, ge=1)
    colmap_process_timeout_seconds: int = Field(default=300, ge=10)
    auto_chain_pipeline: bool = True

    # Open3D Point-Cloud Processing settings
    pointcloud_workspace_dir: Path = Path("reconstruction/pointcloud")
    max_pointcloud_file_size_bytes: int = Field(default=200 * 1024 * 1024, ge=1)

    # Dense 3D Reconstruction (MVS) settings
    dense_workspace_dir: Path = Path("reconstruction/dense")
    colmap_dense_executable: str | None = None
    openmvs_bin_dir: str | None = None
    dense_min_registered_cameras: int = Field(default=4, ge=2)
    dense_min_sparse_points: int = Field(default=100, ge=10)
    dense_max_image_size: int = Field(default=1600, ge=256)
    dense_process_timeout_seconds: int = Field(default=600, ge=30)

    # Mesh Reconstruction & Optimization settings
    mesh_workspace_dir: Path = Path("reconstruction/mesh")
    max_mesh_input_pointcloud_size_bytes: int = Field(default=200 * 1024 * 1024, ge=1)

    # Geometric Feature Recognition settings
    geometry_workspace_dir: Path = Path("geometry")

    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: object) -> list[str]:
        """Support comma-separated strings or lists for CORS allowed origins."""
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("allowed_origins must be a list of strings or comma-separated string")

    @property
    def resolved_storage_dir(self) -> Path:
        """Return absolute path to the configured storage directory."""
        if self.storage_dir.is_absolute():
            return self.storage_dir.resolve()
        return (REPO_ROOT / self.storage_dir).resolve()

    @property
    def resolved_colmap_workspace_dir(self) -> Path:
        """Return absolute path to the configured COLMAP workspace directory."""
        if self.colmap_workspace_dir.is_absolute():
            return self.colmap_workspace_dir.resolve()
        return (REPO_ROOT / self.colmap_workspace_dir).resolve()

    @property
    def resolved_pointcloud_workspace_dir(self) -> Path:
        """Return absolute path to the configured Open3D point-cloud workspace directory."""
        if self.pointcloud_workspace_dir.is_absolute():
            return self.pointcloud_workspace_dir.resolve()
        return (REPO_ROOT / self.pointcloud_workspace_dir).resolve()

    @property
    def resolved_dense_workspace_dir(self) -> Path:
        """Return absolute path to the configured dense MVS reconstruction directory."""
        if self.dense_workspace_dir.is_absolute():
            return self.dense_workspace_dir.resolve()
        return (REPO_ROOT / self.dense_workspace_dir).resolve()

    @property
    def resolved_mesh_workspace_dir(self) -> Path:
        """Return absolute path to the configured mesh reconstruction workspace directory."""
        if self.mesh_workspace_dir.is_absolute():
            return self.mesh_workspace_dir.resolve()
        return (REPO_ROOT / self.mesh_workspace_dir).resolve()

    @property
    def resolved_geometry_workspace_dir(self) -> Path:
        """Return absolute path to the configured geometry recognition workspace directory."""
        if self.geometry_workspace_dir.is_absolute():
            return self.geometry_workspace_dir.resolve()
        return (REPO_ROOT / self.geometry_workspace_dir).resolve()


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
