# Geometric Understanding and Feature Recognition (Step 9)

## Overview

The geometric feature recognition module analyzes reconstructed 3D meshes (`optimized_mesh.ply` or `raw_mesh.ply` from Step 8) **read-only** without modifying coordinates, units, or source mesh files. It extracts CAD-relevant features, segments the mesh into non-overlapping regions, evaluates surface variation and symmetry, and generates a structured **CAD-readiness report** for downstream parametric/hybrid/NURBS CAD generation.

## Architecture

- **Schemas:** `backend/app/schemas/features.py`
  - `DetectedFeature`, `PlaneRelationship`, `MeshRegionSegment`, `SurfaceCharacteristicsSummary`, `SymmetryFinding`, `CadReadinessReport`, `CoordinateSystemInfo`, `FeatureProvenance`, `FeatureRecognitionReportResponse`, `FeatureRecognitionJobResponse`
- **Modular Detectors:** `backend/app/services/feature_detectors/`
  - `base.py` — `MeshAnalysisContext` (precomputes face normals, areas, adjacency, dihedral angles, local covariance surface variation, and boundary loops; enforces exclusive face-to-region assignment).
  - `plane_detector.py` — `PlanarFeatureDetector` (normal-consistent RANSAC + weighted PCA refinement + connected component splitting + pairwise parallel/coplanar/perpendicular/angled relationships).
  - `cylinder_detector.py` — `CylindricalFeatureDetector` (normal cross-product axis estimation + 2D Kåsa circle fitting + convex shaft/boss vs. concave bore classification + angular arc coverage check).
  - `sphere_detector.py` — `SphericalFeatureDetector` (normal-ray intersection + weighted algebraic 3D sphere RANSAC for spherical domes and balls without forcing freeform blobs into spheres).
  - `circular_detector.py` — `CircularAndHoleDetector` (classifies concave bores as `through_hole`, `blind_hole`, or `unknown` from end-plane evidence; detects interior circular open boundary loops without inventing holes from scan cutoffs).
  - `mechanical_detector.py` — `MechanicalFeatureDetector` (detects `slot_or_groove` from opposing inward-facing walls + perpendicular floor, and `boss_or_shaft_section` from coaxial/adjacent convex cylinders).
  - `surface_symmetry_detector.py` — segments remaining unassigned surfaces (`curved`, `irregular`, `uncertain`), computes bilateral/rotational/repeated-feature symmetry, classifies overall object geometry (`mechanical_prismatic`, `rotational`, `organic_freeform`, `mixed_mechanical_and_freeform`, `irregular_or_insufficient`), and generates `CadReadinessReport`.
- **Job Orchestration & Persistence:** `backend/app/services/feature_recognition_service.py`
  - Persists job tracking in `storage/projects/{project_id}/metadata/features.json` and full outputs in `geometry/{project_id}/{job_id}/report.json` and `segmentation.json`, including `FeatureProvenance` and `mesh_quality_warnings`.
- **API Router:** `backend/app/api/v1/features.py`
- **Frontend Workbench:** `frontend/src/pages/FeaturesPage.tsx` and `frontend/src/api/features.ts` — allows selecting a completed mesh, configuring units/variant, running feature analysis, monitoring job status, and inspecting detected features, warnings, segmentation, symmetry, and provenance.

## API Endpoints

- `POST /api/v1/projects/{project_id}/features` (`202 Accepted`) — start feature recognition for a completed Step 8 `mesh_job_id`.
- `GET /api/v1/projects/{project_id}/features` (`200 OK`) — list feature recognition jobs for a project.
- `GET /api/v1/projects/{project_id}/features/{job_id}` (`200 OK`) — get job status and high-level summary.
- `GET /api/v1/projects/{project_id}/features/{job_id}/report` (`200 OK` when completed, `409` if unfinished, `422` if failed) — retrieve the complete feature, segmentation, symmetry, and CAD-readiness report.

## Confidence & Evidence Classification

Every detected feature carries:
- **`evidence_classification`:**
  - `measured`: directly supported by reconstructed geometry within fitting and angular thresholds.
  - `inferred`: estimated from partial arcs, noisy surfaces, or open boundary loops without full end-wall confirmation.
  - `unknown`: insufficient evidence (e.g., fragmented patches or uncalibrated units).
- **`confidence_score` (`0.0–1.0`):** derived empirically from RMS geometric fitting error, normal alignment, and angular/surface coverage.
- **Units:** Defaults to `unknown` unless explicitly calibrated; never assumes millimeters.

## Known Limitations

- Primitive detectors target planar, cylindrical, circular hole/opening, and orthogonal slot/groove geometry; conical, toroidal, and helical thread surfaces are segmented as `curved` or `irregular` until specialized detectors or AI segmenters are added.
- Very small or heavily smoothed features below mesh triangle resolution cannot be reliably separated.
- Symmetry evaluation samples discrete rotational orders (`180°`, `120°`, `90°`) and PCA reflection planes; partial/occluded scans may lower symmetry confidence.

## Integration with Future CAD Generation (Step 10+)

`CadReadinessReport` routes downstream CAD generation without hardcoding object types:
- `ready_parametric` → planar sketches/extrusions, cylindrical revolutions, and boolean hole/slot cuts.
- `ready_hybrid` → combines parametric primitives with NURBS surface patches via B-Rep sewing.
- `ready_freeform_nurbs` → freeform surface fitting without forcing box/cylinder primitives.
- `mesh_fallback_only` → preserves the high-quality Step 8 mesh when geometric reliability is insufficient.
