"""Automatic scene and object classification for adaptive 3D reconstruction routing."""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from .storage_service import ColmapJobPaths, atomic_write_json, ensure_within_base, read_json_file

SceneCategory = Literal[
    "mechanical_object",
    "household_object",
    "furniture",
    "irregular_object",
    "indoor_room",
    "unknown_scene",
]

SfmProfile = Literal["video_room", "video_object", "object_stills"]


@dataclass(frozen=True)
class SceneClassification:
    """Automatic scene/object routing recommendation backed by observable evidence."""

    category: SceneCategory
    recommended_sfm_profile: SfmProfile
    recommended_mesh_algorithm: Literal["poisson", "ball_pivoting", "alpha_shape"]
    confidence: float
    evidence_reasons: list[str]
    architectural_line_score: float


_ROOM_KEYWORDS = (
    "room",
    "indoor",
    "interior",
    "bedroom",
    "kitchen",
    "office",
    "living",
    "hall",
    "apartment",
    "studio",
    "floorplan",
    "wall",
    "space",
)
_FURNITURE_KEYWORDS = ("chair", "table", "desk", "sofa", "couch", "cabinet", "shelf", "bed", "stool")
_MECHANICAL_KEYWORDS = (
    "bracket",
    "gear",
    "flange",
    "shaft",
    "bolt",
    "nut",
    "valve",
    "bearing",
    "housing",
    "part",
    "mechanical",
    "machined",
    "cad",
    "plate",
    "block",
)
_HOUSEHOLD_KEYWORDS = (
    "mouse",
    "cup",
    "mug",
    "bottle",
    "screwdriver",
    "tool",
    "shoe",
    "phone",
    "lamp",
    "mug",
    "keyboard",
)


def _compute_architectural_line_score(images_dir: Path, max_samples: int = 8) -> float:
    """Estimate normalized prevalence of long vertical/horizontal structural lines."""
    if not images_dir.is_dir():
        return 0.0

    files = sorted(
        p for p in images_dir.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    if not files:
        return 0.0

    step = max(1, len(files) // max_samples)
    sampled = files[::step][:max_samples]
    scores: list[float] = []

    for img_path in sampled:
        img = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
        if img is None or img.size == 0:
            continue
        h, w = img.shape[:2]
        min_dim = max(min(h, w), 1)
        edges = cv2.Canny(img, 60, 160)
        lines = cv2.HoughLinesP(
            edges,
            rho=1,
            theta=np.pi / 180.0,
            threshold=45,
            minLineLength=int(min_dim * 0.16),
            maxLineGap=int(min_dim * 0.03),
        )
        if lines is None:
            scores.append(0.0)
            continue

        ortho_len = 0.0
        for line in np.asarray(lines).reshape(-1, 4):
            dx = abs(float(line[2] - line[0]))
            dy = abs(float(line[3] - line[1]))
            length = float(np.hypot(dx, dy))
            angle = abs(float(np.degrees(np.arctan2(dy, max(dx, 1e-6)))))
            if angle <= 12.0 or angle >= 78.0:
                ortho_len += length
        scores.append(min(1.0, ortho_len / float(min_dim * 6.0)))

    return round(float(np.mean(scores)), 3) if scores else 0.0


def classify_project_scene(
    project_name: str,
    project_description: str | None,
    job_paths: ColmapJobPaths,
) -> SceneClassification:
    """Classify uploaded media into an object or indoor room category for adaptive routing."""
    text = f"{project_name} {project_description or ''}".lower()
    prep_path = ensure_within_base(job_paths.workspace / "prepared_media.json", job_paths.workspace)
    prep_data = read_json_file(prep_path, {}) if prep_path.is_file() else {}

    has_video = int(prep_data.get("input_video_count", 0)) > 0
    prepared_photos = int(prep_data.get("prepared_image_count", 0))
    extracted_frames = int(prep_data.get("extracted_video_frame_count", 0))
    video_only = has_video and prepared_photos == 0

    line_score = _compute_architectural_line_score(job_paths.images)
    reasons: list[str] = []

    if any(kw in text for kw in _ROOM_KEYWORDS):
        reasons.append("Project title/description specifies an indoor room or architectural space.")
        if line_score >= 0.25:
            reasons.append(f"Strong orthogonal structural line score ({line_score:.2f}) supports room geometry.")
        category: SceneCategory = "indoor_room"
        conf = 0.88 if line_score >= 0.25 else 0.78
    elif any(kw in text for kw in _MECHANICAL_KEYWORDS):
        reasons.append("Project metadata indicates a mechanical component or machined part.")
        category = "mechanical_object"
        conf = 0.85
    elif any(kw in text for kw in _FURNITURE_KEYWORDS):
        reasons.append("Project metadata indicates furniture.")
        category = "furniture"
        conf = 0.82
    elif any(kw in text for kw in _HOUSEHOLD_KEYWORDS):
        reasons.append("Project metadata indicates a household object or tool.")
        category = "household_object"
        conf = 0.82
    elif video_only and line_score >= 0.35:
        reasons.append(
            f"Continuous panning video ({extracted_frames} keyframes) with prominent architectural lines ({line_score:.2f})."
        )
        category = "indoor_room"
        conf = 0.72
    elif video_only:
        reasons.append(
            f"Video capture ({extracted_frames} keyframes) without specific part hints; routing to general reconstruction."
        )
        category = "unknown_scene"
        conf = 0.55
    else:
        reasons.append("Multi-view still images without narrow category hints; using general-purpose fallback.")
        category = "unknown_scene"
        conf = 0.5

    if category == "indoor_room":
        sfm_profile: SfmProfile = "video_room" if has_video else "object_stills"
        mesh_algo = "poisson"
    elif has_video:
        sfm_profile = "video_object" if extracted_frames >= 6 else "object_stills"
        mesh_algo = "ball_pivoting" if category == "mechanical_object" else "poisson"
    else:
        sfm_profile = "object_stills"
        mesh_algo = "ball_pivoting" if category == "mechanical_object" else "poisson"

    result = SceneClassification(
        category=category,
        recommended_sfm_profile=sfm_profile,
        recommended_mesh_algorithm=mesh_algo,
        confidence=conf,
        evidence_reasons=reasons,
        architectural_line_score=line_score,
    )
    out_path = ensure_within_base(job_paths.workspace / "scene_classification.json", job_paths.workspace)
    atomic_write_json(out_path, asdict(result))
    return result
