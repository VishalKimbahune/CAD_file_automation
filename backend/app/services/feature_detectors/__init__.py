"""Modular geometric feature detectors for general-purpose CAD understanding."""

from .base import FeatureDetector, MeshAnalysisContext, build_mesh_analysis_context
from .circular_detector import CircularAndHoleDetector
from .cylinder_detector import CylindricalFeatureDetector
from .mechanical_detector import MechanicalFeatureDetector
from .plane_detector import PlanarFeatureDetector, compute_plane_relationships
from .sphere_detector import SphericalFeatureDetector
from .surface_symmetry_detector import (
    build_cad_readiness_report,
    classify_object_geometry,
    compute_surface_characteristics,
    detect_symmetry_and_repetition,
    segment_remaining_surfaces,
)

__all__ = [
    "CircularAndHoleDetector",
    "CylindricalFeatureDetector",
    "FeatureDetector",
    "MechanicalFeatureDetector",
    "MeshAnalysisContext",
    "PlanarFeatureDetector",
    "SphericalFeatureDetector",
    "build_cad_readiness_report",
    "build_mesh_analysis_context",
    "classify_object_geometry",
    "compute_plane_relationships",
    "compute_surface_characteristics",
    "detect_symmetry_and_repetition",
    "segment_remaining_surfaces",
]
