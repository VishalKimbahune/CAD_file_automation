# CAD_file_automation — Complete Project Documentation

**Repository:** `CAD_file_automation` (`D:\CAD_file_automation`)  
**Remote:** `https://github.com/VishalKimbahune/CAD_file_automation.git`  
**Status Snapshot:** Steps 1–9, 6A (Windows COLMAP CLI integration), 10 (Frontend Workbench + 3D Visualization), and 12 (Dense MVS Engine Framework) implemented; Parametric CAD generation & STEP export (`cad/`, Step 11+) remain planned next stages.

---

## Table of Contents

1. [Project Vision & Engineering Principles](#1-project-vision--engineering-principles)
2. [Technology Stack](#2-technology-stack)
3. [System & Software Architecture](#3-system--software-architecture)
4. [Repository Structure & Module Inventory](#4-repository-structure--module-inventory)
5. [Technical Implementation Reference](#5-technical-implementation-reference)
   - [Configuration & Environment Variables](#51-configuration--environment-variables)
   - [Complete REST API Surface](#52-complete-rest-api-surface)
   - [Storage Isolation, Security & Concurrency](#53-storage-isolation-security--concurrency)
   - [Pipeline Stage Mechanics (Steps 5–12)](#54-pipeline-stage-mechanics-steps-512)
   - [Frontend Workbench & 3D Viewer Mechanics](#55-frontend-workbench--3d-viewer-mechanics)
   - [Verification, Test Coverage & Real-Data Diagnostics](#56-verification-test-coverage--real-data-diagnostics)
6. [Theoretical & Mathematical Foundations](#6-theoretical--mathematical-foundations)
   - [Photogrammetry & Structure-from-Motion (SfM)](#61-photogrammetry--structure-from-motion-sfm)
   - [Multi-View Stereo (MVS) Dense Reconstruction](#62-multi-view-stereo-mvs-dense-reconstruction)
   - [Point-Cloud Filtering & Normal Estimation](#63-point-cloud-filtering--normal-estimation)
   - [Surface Mesh Reconstruction & Topological Validation](#64-surface-mesh-reconstruction--topological-validation)
   - [Geometric Feature Recognition & CAD-Readiness Classification](#65-geometric-feature-recognition--cad-readiness-classification)
   - [Hybrid AI + Traditional SfM Constraints](#66-hybrid-ai--traditional-sfm-constraints)
   - [Parametric CAD, NURBS & STEP Roadmap (Step 11+)](#67-parametric-cad-nurbs--step-roadmap-step-11)
7. [Known Limitations & Operational Guidelines](#7-known-limitations--operational-guidelines)

---

## 1. Project Vision & Engineering Principles

`CAD_file_automation` converts multi-view photographs and videos of arbitrary physical objects (mechanical parts, tools, household items, industrial hardware, curved/organic surfaces, or mixed-geometry objects) into 3D reconstructions, segmented geometric understanding, and downstream editable parametric/hybrid CAD models with STEP export.

Core engineering invariants enforced across every stage:

1. **General-purpose geometry:** Never hardcodes rules for a single object class (such as a specific tool). Supports prismatic, rotational, organic/freeform, and mixed hybrid geometries.
2. **Evidence & provenance honesty:** Separates **`measured`** (directly supported by reconstructed geometry), **`reconstructed`** (algorithmic interpolation/meshing), **`inferred`** (partial/indirect evidence), and **`unknown`** (missing units or insufficient evidence).
3. **Coordinate & scale integrity:** Traditional monocular Structure-from-Motion has gauge freedom (arbitrary uncalibrated scale `sfm_arbitrary_scale`, `scale_calibrated=false`). The pipeline never invents millimeters or silently rescales/shifts coordinates.
4. **Honest quality & failure reporting:** Watertightness, manifoldness, geometric deviation (`rms_distance`), camera registration ratio, and feature confidence (`0.0–1.0`) are computed empirically rather than fabricated. When reconstruction quality is insufficient, the system surfaces warnings, blockers, and a `mesh_fallback_only` strategy.
5. **Original-byte preservation:** Uploaded images, videos, point clouds, and meshes are never overwritten or destructively recompressed in storage.

---

## 2. Technology Stack

### 2.1 Backend & Scientific Computing (`backend/requirements.txt`)

| Layer | Technology / Package | Role in Project |
|---|---|---|
| **Runtime** | Python `3.11.9` (`backend/.venv`) | Primary backend execution environment |
| **Web Framework** | `fastapi`, `uvicorn[standard]`, `python-multipart` | Async REST API, Swagger/OpenAPI docs, streaming multipart uploads |
| **Validation & Config** | `pydantic`, `pydantic-settings`, `python-dotenv` | Strict schema validation, `.env` settings loading, field bounds |
| **Computer Vision** | `opencv-python` (`cv2`) | Image decoding, EXIF orientation normalization, resizing, video frame extraction with duplicate filtering |
| **3D Geometry Processing** | `open3d`, `trimesh` | Point-cloud filtering/normals, Poisson/BPA/Alpha meshing, Taubin/quadric optimization, topology & adjacency analysis, GLB/STL preview export |
| **Numerical & Linear Algebra** | `numpy`, `scipy` | Vectorized RANSAC, weighted SVD/PCA, 2D Kåsa circle fitting, 3D sphere fitting, curvature & symmetry math |
| **Reserved Persistence / Queue Stack** | `sqlalchemy`, `psycopg[binary]`, `redis`, `celery` | Installed in `.venv` for future PostgreSQL/Redis/Celery scaling (current prototype uses atomic JSON + FastAPI `BackgroundTasks` + thread locks) |
| **Testing** | `pytest`, `httpx` | Automated API & pipeline test suite (`TestClient`) |

### 2.2 External Photogrammetry & MVS Engines

| Engine | Version / Build | Status | Capabilities |
|---|---|---|---|
| **COLMAP** (`D:\Tools\COLMAP\COLMAP.bat`) | `4.2.1` Windows **no-CUDA** | **Active (Primary)** | CPU SIFT `feature_extractor`, `exhaustive_matcher`, `mapper` (Sparse SfM), `image_undistorter`. Lacks CUDA `patch_match_stereo` in CPU-only binary. |
| **COLMAP CUDA** (`COLMAP_DENSE_EXECUTABLE`) | Optional external binary | Optional / Unconfigured | Full CUDA `patch_match_stereo` + `stereo_fusion` for MVS when NVIDIA GPU + CUDA COLMAP build is configured. |
| **OpenMVS** (`OPENMVS_BIN_DIR`) | Optional (`InterfaceCOLMAP`, `DensifyPointCloud`) | Optional / Uninstalled | CPU-capable dense PatchMatch MVS alternative requiring no CUDA. |
| **VGGT / Pi3 / SAM 2** | Adapter Interfaces (`engines/`, `segmentation_service.py`) | **Disabled Stubs** | Modular Option-1 hybrid AI adapters (`ENABLE_VGGT_ENGINE=false`, etc.); no PyTorch or checkpoints installed. |

### 2.3 Frontend Workbench (`frontend/package.json`)

| Package | Version Constraint | Role |
|---|---|---|
| **React + React DOM** | `^18.3.1` | Component UI & state management (`WorkbenchContext`) |
| **TypeScript** | `^5.6.3` | Static typing across API client (`src/api/types.ts`) and UI |
| **Vite** | `^6.0.3` (`@vitejs/plugin-react` `^4.3.4`) | Dev server, HMR, production bundling |
| **Tailwind CSS** | `^3.4.16` (+ `postcss`, `autoprefixer`) | Neutral charcoal/grey engineering CAD workstation theme (`#cad-*`) |
| **Three.js + React Three Fiber** | `three` `^0.170.0`, `@react-three/fiber` `^8.17.10` | Real-time 3D viewport loading real `.ply`, `.glb`, and `.stl` files via `PLYLoader`, `GLTFLoader`, `STLLoader`, `OrbitControls` |
| **React Router** | `^6.28.0` | Multi-stage workbench routing (`/`, `/upload`, `/projects`, `/images`, `/videos`, `/reconstruction`, `/dense`, `/point-clouds`, `/meshes`, `/features`, `/cad-models`, `/exports`) |
| **Axios + Lucide React** | `axios` `^1.7.9`, `lucide-react` `^0.468.0` | HTTP client with upload progress events + CAD/UI iconography |

---

## 3. System & Software Architecture

### 3.1 End-to-End Pipeline Architecture

```mermaid
flowchart LR
    U["User Media (JPG, PNG, WEBP, MP4, MOV, AVI)"] --> API["FastAPI v1 Endpoints"]
    API --> ST["Isolated Storage (storage/projects/uuid)"]
    ST --> MP["Media Prep (OpenCV EXIF + Video Frames)"]
    MP --> SFM["Step 6: Sparse SfM (COLMAP CPU SIFT + Mapper)"]
    SFM --> MVS["Step 12: Dense MVS (COLMAP CUDA or OpenMVS CPU)"]
    SFM -->|"Sparse PLY"| PC["Step 7: Open3D Point Cloud Processing"]
    MVS -->|"Dense PLY"| PC
    PC --> MS["Step 8: Mesh Reconstruction (Poisson, BPA, Alpha Shape)"]
    MS --> FR["Step 9: Geometric Feature Recognition & CAD Readiness"]
    FR -->|"Planned Step 11+"| CAD["Parametric B-Rep / NURBS + STEP Export"]

    subgraph VIEW["React + Three.js Workbench"]
        VP["3D Viewport (PLY, GLB, STL)"]
        INSP["Right Inspector & Pipeline Stepper"]
    end

    SFM -.->|"sparse-ply"| VP
    MVS -.->|"dense file"| VP
    PC -.->|"processed PLY"| VP
    MS -.->|"optimized PLY / GLB / STL"| VP
    FR -.->|"report JSON"| INSP
```

### 3.2 Hybrid Reconstruction Architecture (Option 1)

Documented in [hybrid_reconstruction_architecture.md](hybrid_reconstruction_architecture.md):

- **Traditional SfM (`colmap`):** Active default (`default_reconstruction_engine="colmap"`). Produces sparse camera poses + sparse 3D points in an arbitrary uncalibrated frame (`sfm_arbitrary_scale`).
- **AI Reconstruction Adapters (`vggt`, `pi3`):** Implemented behind a shared `ReconstructionEngine` abstract base class (`backend/app/services/engines/base.py`). Disabled by default to avoid installing PyTorch or violating VRAM constraints before licensing checks.
- **Segmentation Interface (`sam2`):** `SegmentationProvider` / `Sam2SegmentationAdapter` in `backend/app/services/segmentation_service.py` reserved for background isolation prior to matching.
- **Fusion & VRAM Policy:**
  - `GPU_VRAM_BUDGET_GB=6.0`, `ALLOW_CONCURRENT_GPU_MODELS=false`, and `GPU_MODEL_EXECUTION_LOCK` serialize GPU workloads for 6–8 GB VRAM hardware.
  - Traditional SfM and AI predictions **cannot be merged directly** (`alignment_required_for_fusion=true`); Open3D similarity alignment, scale normalization, and confidence filtering are mandatory prerequisites.

### 3.3 Backend Layered Pattern

1. **API Layer (`backend/app/api/`):** FastAPI routers parse UUIDs, multipart forms, query params, and inject `Settings` via `Depends(get_settings)`. Long-running tasks return `202 Accepted` immediately and enqueue work on FastAPI `BackgroundTasks`.
2. **Schema Layer (`backend/app/schemas/`):** Pydantic v2 DTOs enforce input constraints (e.g., `poisson_depth` in `[4, 12]`, `voxel_size > 0`) and standardize outputs.
3. **Service & Engine Layer (`backend/app/services/`):** Business logic, Open3D/NumPy/SciPy geometry algorithms, subprocess wrappers (`colmap_service.py`), engine registries (`engines/`, `dense_engines/`, `mesh_engines/`), and pluggable detectors (`feature_detectors/`).
4. **Storage Layer (`storage_service.py`):** Per-project UUID isolation, path-containment guards, thread locks per project, and atomic JSON/artifact writes.

---

## 4. Repository Structure & Module Inventory

```text
CAD_file_automation/
├── .env.example                     # Safe default environment variables
├── .gitignore                       # Ignores .venv, node_modules, .env, storage, heavy outputs
├── README.md                        # Setup, quickstart, API summary
├── backend/
│   ├── requirements.txt             # Backend Python dependencies
│   ├── app/
│   │   ├── main.py                  # FastAPI app factory, lifespan, CORS middleware
│   │   ├── core/
│   │   │   ├── config.py            # Pydantic BaseSettings (.env loader)
│   │   │   └── logging.py           # Logging formatter configuration
│   │   ├── api/
│   │   │   ├── health.py            # GET /, GET /health
│   │   │   ├── router.py            # Top-level router registration (/api/v1)
│   │   │   └── v1/                  # projects, uploads, reconstructions, dense, pointclouds, meshes, features, system
│   │   ├── schemas/                 # Pydantic schemas for all 8 v1 domains
│   │   └── services/
│   │       ├── colmap_service.py            # Subprocess runner (.bat safe), binary/txt parser, PLY export
│   │       ├── media_prep_service.py        # Image EXIF/resize & video interval/diff extraction
│   │       ├── reconstruction_service.py    # Sparse job tracking & engine dispatch
│   │       ├── dense_reconstruction_service.py # Sparse readiness gating + MVS orchestration
│   │       ├── pointcloud_service.py        # Open3D downsampling, SOR/ROR, normal estimation
│   │       ├── mesh_service.py              # Surface meshing, cleanup, deviation & CAD strategy
│   │       ├── feature_recognition_service.py  # Read-only detector orchestration & readiness report
│   │       ├── segmentation_service.py      # SAM 2 stub & capability status
│   │       ├── project_service.py           # Project CRUD metadata
│   │       ├── upload_service.py            # Chunked upload streaming & magic-byte checks
│   │       ├── storage_service.py           # Path guards, atomic writes, workspace path builders
│   │       ├── system_service.py            # Safe runtime info
│   │       ├── engines/                     # base, registry, colmap_engine, vggt_engine, pi3_engine
│   │       ├── dense_engines/               # base, colmap_mvs_engine, openmvs_engine
│   │       ├── mesh_engines/                # base, registry, poisson_engine, ball_pivoting_engine, alpha_shape_engine
│   │       └── feature_detectors/           # base, plane, cylinder, sphere, circular, mechanical, surface_symmetry
│   └── tests/                       # 9 test modules covering 53 automated tests
├── frontend/
│   ├── package.json                 # Vite, React 18, R3F, Three.js, Tailwind, Axios
│   └── src/
│       ├── App.tsx                  # Shell layout + React Router routes
│       ├── context/WorkbenchContext.tsx # Global polling, active project, artifact selection
│       ├── api/                     # Modular Axios clients + TypeScript contracts
│       ├── components/
│       │   ├── layout/              # TopToolbar, Sidebar, RightInspector, SettingsModal
│       │   └── workspace/           # Viewport3D, PipelineStepper, UploadWorkspace, PhotoGallery
│       ├── pages/                   # WorkbenchPage, ProjectsPage, ReconstructionPage, DenseReconstructionPage, GeometryStagePages, FeaturesPage
│       └── utils/                   # Formatters & client upload validation
├── reconstruction/                  # Runtime COLMAP, Dense MVS, PointCloud, Mesh workspaces
├── geometry/                        # Step 9 feature recognition outputs (report.json, segmentation.json)
├── storage/                         # Project uploads & per-stage JSON metadata
├── cad/                             # Planned Step 11+ generators/ and exporters/
└── docs/                            # Architecture, feature recognition, and complete docs
```

---

## 5. Technical Implementation Reference

### 5.1 Configuration & Environment Variables

Defined in [config.py](../backend/app/core/config.py) and [.env.example](../.env.example):

| Variable | Default | Purpose |
|---|---|---|
| `APP_NAME` / `APP_VERSION` / `APP_ENV` | `CAD_file_automation` / `0.1.0` / `development` | Application metadata |
| `API_V1_PREFIX` | `/api/v1` | Versioned API prefix |
| `ALLOWED_ORIGINS` | `localhost:3000`, `127.0.0.1:3000`, `localhost:5173`, `127.0.0.1:5173` | CORS origins |
| `MAX_UPLOAD_FILE_SIZE_BYTES` / `MAX_UPLOAD_FILES_PER_REQUEST` | `104857600` (100 MB) / `50` | Streaming media upload caps (`1 MB` chunks) |
| `DEFAULT_RECONSTRUCTION_ENGINE` | `colmap` | Primary engine (`colmap`, `vggt`, `pi3`) |
| `ENABLE_VGGT_ENGINE` / `ENABLE_PI3_ENGINE` / `ENABLE_SAM2_SEGMENTATION` | `false` | Opt-in AI flags |
| `GPU_VRAM_BUDGET_GB` / `ALLOW_CONCURRENT_GPU_MODELS` | `6.0` / `false` | Sequential GPU memory guard |
| `COLMAP_EXECUTABLE` | `colmap` (configured via `.env` on Windows e.g. `D:\Tools\COLMAP\COLMAP.bat`) | COLMAP launcher command or path |
| `COLMAP_USE_GPU` / `COLMAP_NUM_THREADS` | `false` / `4` | CPU-only SIFT execution settings |
| `COLMAP_MAX_IMAGE_SIZE` | `1600` | Max prepared image long-edge pixels |
| `COLMAP_VIDEO_FRAME_INTERVAL` / `COLMAP_MAX_VIDEO_FRAMES` | `1.0` s / `30` frames | Video sampling bounds |
| `COLMAP_MIN_IMAGES` / `COLMAP_PROCESS_TIMEOUT_SECONDS` | `3` / `300` s | Minimum usable prepared images & per-stage timeout |
| `DENSE_MIN_REGISTERED_CAMERAS` / `DENSE_MIN_SPARSE_POINTS` | `4` / `100` | Sparse MVS readiness minimums |
| `DENSE_MAX_IMAGE_SIZE` / `DENSE_PROCESS_TIMEOUT_SECONDS` | `1600` / `600` s | Dense MVS image resolution cap & timeout |
| `MAX_POINTCLOUD_FILE_SIZE_BYTES` / `MAX_MESH_INPUT_POINTCLOUD_SIZE_BYTES` | `209715200` (200 MB) | Point cloud & mesh input size limit |

### 5.2 Complete REST API Surface

#### Health & System Capability
- `GET /` — API root navigation metadata
- `GET /health` — Service health & version
- `GET /api/v1/system/info` — App version & Python runtime info (no env/secret leakage)
- `GET /api/v1/system/colmap-status` — COLMAP binary presence, version regex detection, GPU flag
- `GET /api/v1/system/engines` — Hybrid engines (`colmap`, `vggt`, `pi3`), `sam2` segmentation, VRAM policy, fusion warning
- `GET /api/v1/system/dense-engines` — Inspects CUDA support in COLMAP (`patch_match_stereo`) and presence of OpenMVS (`InterfaceCOLMAP`, `DensifyPointCloud`)
- `GET /api/v1/system/mesh-algorithms` — Lists verified Step 8 meshers (`poisson`, `ball_pivoting`, `alpha_shape`)

#### Projects & Media Uploads
- `POST /api/v1/projects` (`201`) — Create UUID-isolated project
- `GET /api/v1/projects` (`200`) — List projects with image/video counts
- `GET /api/v1/projects/{project_id}` (`200`) — Retrieve single project metadata
- `POST /api/v1/projects/{project_id}/uploads` (`201`) — Multi-file streaming upload (`files`), magic-byte signature validation
- `GET /api/v1/projects/{project_id}/uploads` (`200`) — List upload metadata
- `GET /api/v1/projects/{project_id}/uploads/{file_id}/file` (`200`) — Stream original unmodified image/video (`inline` or `?download=true`)
- `DELETE /api/v1/projects/{project_id}/uploads/{file_id}` (`200`) — Delete file & metadata safely within project

#### Step 6: Sparse SfM Reconstruction (COLMAP)
- `POST /api/v1/projects/{project_id}/reconstructions` (`202`) — Queue background sparse SfM job
- `GET /api/v1/projects/{project_id}/reconstructions` (`200`) — List sparse jobs
- `GET /api/v1/projects/{project_id}/reconstructions/{job_id}` (`200`) — Job status & stage (`queued`, `preparing`, `feature_extraction`, `feature_matching`, `sparse_reconstruction`, `completed`, `failed`)
- `GET /api/v1/projects/{project_id}/reconstructions/{job_id}/result` (`200` / `409` if running / `422` if failed) — Validated summary (`num_cameras`, `num_registered_images`, `num_sparse_points`, `coordinate_frame`, `scale_calibrated`)
- `GET /api/v1/projects/{project_id}/reconstructions/{job_id}/sparse-ply` (`200`) — Read-only binary `points3D.*` converted dynamically to downloadable/viewable RGB `.ply`
- `GET /api/v1/projects/{project_id}/reconstructions/{job_id}/inputs` (`200`) — Maps prepared images back to uploaded files & registration status
- `GET /api/v1/projects/{project_id}/reconstructions/{job_id}/dense-readiness` (`200`) — Evaluates camera registration count, sparse points, blockers, warnings, and capture recommendations

#### Step 12: Dense Multi-View Stereo (MVS)
- `POST /api/v1/projects/{project_id}/dense-reconstructions` (`202`) — Queue dense MVS (`colmap_mvs` or `openmvs`) after readiness check
- `GET /api/v1/projects/{project_id}/dense-reconstructions` (`200`) — List dense jobs
- `GET /api/v1/projects/{project_id}/dense-reconstructions/{job_id}` (`200`) — Status & `DenseQualityReport`
- `GET /api/v1/projects/{project_id}/dense-reconstructions/{job_id}/file` (`200`) — Serve generated dense `.ply`

#### Step 7: Point-Cloud Processing (Open3D)
- `POST /api/v1/projects/{project_id}/point-clouds` (`202`) — Upload `.ply`/`.pcd`/`.xyz` (`file`) and run voxel downsampling, SOR, ROR, normal estimation/orientation
- `GET /api/v1/projects/{project_id}/point-clouds` / `/{job_id}` / `/{job_id}/output` / `/{job_id}/file`

#### Step 8: Mesh Reconstruction & Optimization
- `POST /api/v1/projects/{project_id}/meshes` (`202`) — Accept either `source_pointcloud_job_id` or uploaded point cloud (`file`), reconstruct via `poisson` / `ball_pivoting` / `alpha_shape`, optimize, evaluate quality/deviation, export `.ply` + `.glb` preview
- `GET /api/v1/projects/{project_id}/meshes` / `/{job_id}` / `/{job_id}/output` / `/{job_id}/file?variant=optimized|raw|glb|stl`

#### Step 9: Geometric Feature Recognition & CAD Readiness
- `POST /api/v1/projects/{project_id}/features` (`202`) — Analyze completed `mesh_job_id` read-only
- `GET /api/v1/projects/{project_id}/features` / `/{job_id}` / `/{job_id}/report`

### 5.3 Storage Isolation, Security & Concurrency

- **Path Traversal Protection:** Every path constructed from API or metadata parameters is verified via `ensure_within_base(path, base_dir)` using `Path.resolve()`. `sanitize_original_filename` strips drive letters, Windows/POSIX separators, null bytes, and `..` components, generating UUID storage filenames (`{uuid}.{ext}`).
- **Streaming Upload Validation:** `upload_service.py` checks extension, MIME type, and file header magic bytes (`\xff\xd8\xff` JPEG, `\x89PNG` PNG, `RIFF...WEBP` WebP, `ftyp` MP4, QuickTime atoms MOV, `RIFF...AVI`/`AVIX` AVI), rejects 0-byte uploads, streams in `1 MB` chunks to a temporary file while counting bytes to enforce the `100 MB` limit mid-stream, and deletes temp files immediately on error.
- **Atomic Persistence:** Metadata JSON files (`project.json`, `uploads.json`, `reconstructions.json`, `dense_reconstructions.json`, `pointclouds.json`, `meshes.json`, `features.json`) and processed `.ply` outputs are written to same-directory temp files (`tempfile.NamedTemporaryFile`) and committed with `os.replace()`.
- **Per-Project Concurrency Locks:** `threading.Lock` instances keyed by `project_id` prevent two active reconstruction/dense/point-cloud/mesh/feature jobs from mutating the same project state or exhausting CPU/RAM concurrently (`409 Conflict` when busy).
- **Windows Batch Process Cleanup:** On Windows, COLMAP is distributed with `COLMAP.bat`; `build_colmap_command()` wraps `.bat`/`.cmd` invocations with `["cmd.exe", "/d", "/c", exe, *args]`, and `_terminate_process_tree()` invokes `taskkill /F /T /PID <pid>` on timeout so grandchild `colmap.exe` processes cannot linger.

### 5.4 Pipeline Stage Mechanics (Steps 5–12)

1. **Media Prep (`media_prep_service.py`):** Reads stored images via `cv2.imread(..., cv2.IMREAD_COLOR)`, scales down only if $\max(w, h) > \text{colmap\_max\_image\_size}$ (`1600 px`) preserving aspect ratio (`INTER_AREA`), and writes `img_0001.jpg..` at quality 95. For videos, calculates frame step from `fps * colmap_video_frame_interval` (default `1.0 s`), downscales preview grayscale crops (`64x64`), and skips near-identical frames (`mean_abs_diff < 2.0`), capped at `colmap_max_video_frames` (`30`).
2. **COLMAP Sparse SfM (`colmap_service.py`):** Runs CPU-only `feature_extractor`, `exhaustive_matcher`, and `mapper`, then reads binary (`cameras.bin`, `images.bin`, `points3D.bin`) or text models, picking the submodel with the highest registered image count (requiring $\ge 1$ camera, $\ge 2$ images, $\ge 1$ 3D point).
3. **Dense MVS (`dense_engines/`):**
   - `ColmapMvsDenseEngine` probes `-h` across `image_undistorter`, `patch_match_stereo`, `stereo_fusion` and explicitly flags `"without gpu support"` builds as incapable of running `patch_match_stereo` instead of failing obscurely.
   - `OpenMvsDenseEngine` uses COLMAP `image_undistorter` -> `InterfaceCOLMAP` -> `DensifyPointCloud` for CPU dense clouds when OpenMVS binaries exist.
4. **Point-Cloud Processing (`pointcloud_service.py`):** Strips `NaN`/`Inf`, computes input `BoundingBoxStats`, runs optional `voxel_down_sample`, `remove_statistical_outlier` (default `nb=20`, `std_ratio=2.0`), optional `remove_radius_outlier`, KD-Tree hybrid `estimate_normals`, and tangent-plane MST normal orientation (with camera-location fallback for tiny clouds).
5. **Mesh Reconstruction (`mesh_service.py` + `mesh_engines/`):**
   - Computes median point spacing via 2nd nearest neighbor (`Open3D KDTree`).
   - Runs `poisson` (Screened Poisson + quantile low-density trimming), `ball_pivoting` (auto multi-radii `[1.5s, 3.0s, 6.0s]`), or `alpha_shape` (auto `2.5s`).
   - Preserves `raw_mesh.ply` alongside `optimized_mesh.ply` (cleanup: duplicate vertices/triangles, non-manifold edge removal, connected-component filtering, optional Taubin smoothing defaulting to `0` iterations when `preserve_sharp_features=true`, optional Quadric decimation with `boundary_weight=1.0`), plus `preview.glb` and `preview.stl` (`trimesh`).
   - Computes point-to-mesh RMS distance (`Open3D RaycastingScene` / KDTree fallback) and dihedral angle histograms to classify geometry (`parametric_primitives`, `hybrid_parametric_freeform`, `freeform_nurbs`, or `mesh_fallback_only`).
6. **Feature Recognition (`feature_recognition_service.py` + `feature_detectors/`):** Operates strictly read-only on `optimized_mesh.ply` / `raw_mesh.ply` via `MeshAnalysisContext`. Executes detectors in order: `PlanarFeatureDetector` -> `CylindricalFeatureDetector` -> `SphericalFeatureDetector` -> `CircularAndHoleDetector` -> `MechanicalFeatureDetector` -> `SurfaceSymmetryAndReadinessAnalyzer`. Every triangle belongs to at most one feature (`unassigned_mask` prevents conflicting primitive labels).

### 5.5 Frontend Workbench & 3D Viewer Mechanics

- **Global Context (`WorkbenchContext.tsx`):** Polls backend health, COLMAP status, hybrid engines, dense engines, project lists, and active job queues (every few seconds while a job is active). Automatically refreshes downstream artifacts on completion.
- **3D Viewport (`Viewport3D.tsx`):**
  - Renders actual backend geometry (`/sparse-ply`, `/dense-reconstructions/{id}/file`, `/point-clouds/{id}/file`, `/meshes/{id}/file?variant=optimized|raw|glb`). Never substitutes fake primitive geometry when artifacts are absent.
  - Supports **Shaded**, **Wireframe**, and **Points** display modes, dynamic point-size slider, axes/grid toggles, camera bounding-box auto-fit, and explicit GPU resource disposal (`disposeObjectTree`) when switching models.
- **Stage Pages:**
  - `WorkbenchPage`: 3D Viewport + `PipelineStepper` tracking 8 stages (`Uploads` -> `Sparse SfM` -> `Dense MVS` -> `Point Cloud` -> `Mesh` -> `Features` -> `CAD Model [Planned]` -> `STEP Export [Planned]`) + `PhotoGallery`.
  - `ReconstructionPage`: Shows uploaded counts, COLMAP CPU/version status, engine selector, live failure banner + recapture tips when `status === "failed"`, and calls `getSparseDenseReadiness` to warn honestly on partial camera registration (`<100%` or low sparse points).
  - `DenseReconstructionPage`, `PointCloudsPage`, `MeshesPage`, `FeaturesPage`: Expose full engine parameters, provenance, deviation/quality metrics, CAD-readiness tier, and artifact links.

### 5.6 Verification, Test Coverage & Real-Data Diagnostics

- **Automated Backend Suite (`backend/tests/`):** **53 passed** (`pytest backend/tests -v`, ~17s):
  - `test_system_endpoints.py` (5): root, health, system info, OpenAPI/Swagger, CORS
  - `test_projects_and_uploads.py` (9): project CRUD, multi-image/video streaming, signature spoofing rejection, size limits, empty files, path traversal
  - `test_colmap_reconstruction.py` (8): COLMAP detection, mocked end-to-end SfM, video frame caps, timeout tree-kill, Windows `.bat` wrapping, concurrent lock
  - `test_hybrid_engines.py` (3): hybrid engine status, VRAM cap rejection, AI stub 501 errors
  - `test_artifact_delivery.py` (3): byte-exact image delivery, sparse `.bin -> .ply`, pointcloud/mesh files
  - `test_dense_reconstruction.py` (5): no-CUDA/OpenMVS capability probe, weak sparse rejection (`3/8` views, `71` pts), mocked MVS scale preservation, cleanup
  - `test_pointcloud_processing.py` (4): PLY/PCD/XYZ loading, downsampling, SOR/ROR, normals, error guards
  - `test_mesh_reconstruction.py` (5): Poisson curved, BPA sharp hole preservation, Step 7->8 chaining, incomplete cloud warnings
  - `test_feature_recognition.py` (11): blocks, cylinders, through-holes, stepped shafts, slots/grooves, mixed geometry, organic non-forcing, noisy non-watertight, spheres
- **Frontend Build:** `npm run typecheck` (`tsc --noEmit`) & `npm run build` (`vite build`) pass cleanly (`0` TypeScript errors).
- **Real-Data Diagnostic Findings (`scredriver` project):**
  - Evaluated `13` uploaded WhatsApp JPEGs of a translucent-handle, chrome-shaft screwdriver on glossy marble tile.
  - Default COLMAP completed with `10/13` registered cameras (`333` sparse points); **only `21.4%` (`280 / 1,309`)** of triangulated observations fell inside the central 40% object box while `~78.6%` tracked the planar glossy marble floor (`PLANAR_OR_PANO`), compounded by stripped EXIF metadata, WhatsApp compression, motion blur (`41 KB`, `lap_var=10.9`), and refractive/specular highlights.
  - Temporary-copy tuning (`peak_threshold=0.004`, `max_num_features=6000`, `max_ratio=0.85`) raised counts to `12/13` views and `1,046–1,056` points, but central-box ratio remained `19.7%` (`418/1,056`), proving proper physical capture (original camera JPEGs + matte textured backdrop + diffuse lighting) is required rather than parameter tweaking alone.

---

## 6. Theoretical & Mathematical Foundations

### 6.1 Photogrammetry & Structure-from-Motion (SfM)

1. **Local Feature Detection (SIFT):** Difference-of-Gaussians scale-space extrema $D(x, y, \sigma) = (G(x, y, k\sigma) - G(x, y, \sigma)) * I(x, y)$ localize scale- and rotation-invariant keypoints, described by 128-D normalized gradient orientation histograms. Candidate correspondences are filtered via Lowe's ratio test ($d_1 / d_2 < \tau_{\text{ratio}}$, default $0.8$).
2. **Two-View Epipolar Geometry:** Pairs are verified with RANSAC estimating either the Fundamental matrix $\mathbf{x}'^\top F \mathbf{x} = 0$ (uncalibrated) or Homography $\mathbf{x}' \sim H \mathbf{x}$ (pure rotation or planar scene). When $>80\%$ of inliers fit $H$ vs $F$ (common on flat marble floors), COLMAP tags the pair `PLANAR_OR_PANO` because planar/panoramic baseline parallax cannot constrain 3D depth well.
3. **Incremental Triangulation & Bundle Adjustment:** Starting from a wide-baseline image pair, COLMAP triangulates initial 3D points $\mathbf{X}_j \in \mathbb{R}^3$, registers new views via Perspective-$n$-Point (PnP), and jointly refines camera extrinsics $(R_i, \mathbf{t}_i)$, intrinsics $\pi_i$ (`SIMPLE_RADIAL`: focal $f$, principal point $(c_x, c_y)$, radial distortion $k_1$), and 3D structure by minimizing total squared reprojection error:
   $$\min_{\{R_i, \mathbf{t}_i, \mathbf{K}_i\}, \{\mathbf{X}_j\}} \sum_{i,j} \rho\!\left(\left\|\mathbf{x}_{ij} - \pi_i(R_i \mathbf{X}_j + \mathbf{t}_i)\right\|_2^2\right)$$
   where $\rho$ is a robust Cauchy/Huber loss.
4. **Gauge Freedom (Scale Ambiguity):** From images alone, scaling all camera translations $\mathbf{t}_i \mapsto s\mathbf{t}_i$ and points $\mathbf{X}_j \mapsto s\mathbf{X}_j$ leaves projections $\pi(s(R\mathbf{X} + \mathbf{t}))$ identical. Thus SfM outputs exist only up to an unknown global similarity transform (`Sim(3)`), which is why `scale_calibrated=false` and `units="unknown"`.

### 6.2 Multi-View Stereo (MVS) Dense Reconstruction

Dense MVS turns sparse poses into millions of points by first undistorting images to a pinhole model (`image_undistorter`) and then solving per-pixel depth & surface normal $(\theta_p, d_p)$ via **PatchMatch Stereo** (`patch_match_stereo` or OpenMVS `DensifyPointCloud`): evaluating Normalized Cross-Correlation (NCC) across small planar-tilted patches projected into neighboring views. **Photometric consistency assumes Lambertian matte surfaces** — translucent refraction and mirror-chrome specularities violate this assumption because apparent color moves dynamically with camera viewing direction $\mathbf{v}$, yielding holes or floating noise without matte coating or structured lighting.

### 6.3 Point-Cloud Filtering & Normal Estimation

Implemented in [pointcloud_service.py](../backend/app/services/pointcloud_service.py):

- **Voxel Grid Downsampling:** Partitions $\mathbb{R}^3$ into cubes of edge $\Delta$ (`voxel_size`) and replaces occupied voxels by their point/color centroids, bounding downstream $O(N)$ complexity while homogenizing sampling density.
- **Statistical Outlier Removal (SOR):** For each point $\mathbf{p}_i$, computes mean distance $\bar{d}_i$ to its $k$ nearest neighbors (`stat_nb_neighbors`). Points outside $\mu_d + \alpha \sigma_d$ (`stat_std_ratio`) are pruned as sparse scanner/MVS noise.
- **Radius Outlier Removal (ROR):** Prunes isolated points having fewer than $n_{\min}$ neighbors inside sphere $\|\mathbf{q} - \mathbf{p}_i\|_2 \le r$.
- **PCA Normal Estimation & Orientation:** Fits the local tangent plane via covariance matrix $\Sigma_i = \frac{1}{|N_i|} \sum_{\mathbf{q} \in N_i} (\mathbf{q} - \bar{\mathbf{q}})(\mathbf{q} - \bar{\mathbf{q}})^\top$; the unit eigenvector corresponding to the smallest eigenvalue $\lambda_0$ gives the undirected normal $\pm\mathbf{n}_i$. Sign consistency is propagated globally over a Riemannian graph via Minimum Spanning Tree (`orient_normals_consistent_tangent_plane`) maximizing $\mathbf{n}_i^\top \mathbf{n}_j$.

### 6.4 Surface Mesh Reconstruction & Topological Validation

Implemented in `mesh_engines/` and `mesh_service.py`:

1. **Screened Poisson Surface Reconstruction:** Interprets oriented points as samples of the gradient $\nabla \chi$ of a solid indicator function $\chi_M$, solving the screened Poisson PDE $\Delta \chi = \nabla \cdot \mathbf{V}$ on an adaptive octree and extracting an isosurface via Marching Cubes. Naturally watertight and noise-tolerant for organic shapes, **but hallucinates smooth membranes across missing regions** — mitigated via low-density quantile vertex trimming (`poisson_density_trim_quantile`).
2. **Ball Pivoting Algorithm (BPA):** Rolls a virtual sphere of radius $\rho \in \{\rho_1, \rho_2, \rho_3\}$ across oriented vertices, forming triangles whenever three vertices touch the sphere without enclosing another vertex. **Interpolatory (zero displacement of measured points)** and preserves open holes and sharp boundaries.
3. **Alpha Shapes:** Subcomplex of the 3D Delaunay triangulation keeping simplices whose circumsphere radius is less than $\alpha$; requires **no normals**.
4. **Feature-Preserving Optimization:** Avoids Laplacian shrinkage on mechanical parts; uses zero-shrinkage dual-pass **Taubin smoothing** ($\lambda > 0, \mu < -\lambda$) only when explicitly requested, and boundary-weighted **Quadric Error Metric (QEM)** decimation.
5. **Topological Validation:** Computes connected components, boundary edge loops ($\deg_{\text{face}}(e) = 1$), Euler characteristic $\chi = V - E + F$, edge/vertex manifoldness, watertightness (validating signed volume only when strictly watertight), and nearest-surface point-to-mesh RMS distance.

### 6.5 Geometric Feature Recognition & CAD-Readiness Classification

Implemented in `feature_detectors/`:

- **Planes (`plane_detector.py`):** Normal-consistent RANSAC checks both Euclidean point-to-plane distance $|(\mathbf{c}_f - \mathbf{p}_0) \cdot \mathbf{n}_0| < \tau_d$ and face normal agreement $\mathbf{n}_f \cdot \mathbf{n}_0 > \cos(7^\circ)$, followed by area-weighted SVD PCA refinement, graph-connected splitting, and pairwise angle classification (`parallel`, `coplanar`, `perpendicular`, `angled`). Curved organic patches with smooth dihedral transitions ($3^\circ < \theta < 25^\circ$) and high local surface variation are explicitly rejected so spheres/blobs aren't faceted into fake CAD planes.
- **Cylinders (`cylinder_detector.py`):** Estimates candidate axis $\mathbf{a} \propto \mathbf{n}_i \times \mathbf{n}_j$ from pairs of vertex normals perpendicular to the cylinder axis, projects vertices onto the orthogonal plane $(\mathbf{u}, \mathbf{v}) \perp \mathbf{a}$, solves circular cross-sections via **Kåsa algebraic circle fit** ($x^2 + y^2 + Ax + By + C = 0$), and checks signed radial dot product to separate convex **shafts/bosses** ($\mathbf{n}_f \cdot \mathbf{r} > 0$) from concave **bores** ($\mathbf{n}_f \cdot \mathbf{r} < 0$) alongside swept angular arc coverage.
- **Spheres (`sphere_detector.py`):** Intersects surface normal rays $\mathbf{p}_i + t\mathbf{n}_i$ in least-squares for center hypotheses and validates radius residuals $R_i = \|\mathbf{x}_i - \mathbf{c}\|_2$ and solid-angle coverage.
- **Holes, Slots & Shaft Sections (`circular_detector.py`, `mechanical_detector.py`):**
  - Concave cylinders capped at both ends classify as `blind_hole` (1 end-plane) or `through_hole` (2 open end-loops spanning both faces); incomplete boundary loops without surrounding wall support never fabricate holes.
  - Opposing parallel inward-facing walls with perpendicular floor plane identify `slot_or_groove`; coaxial adjacent convex cylinders detect `boss_or_shaft_section`.
- **Curvature & Symmetry (`surface_symmetry_detector.py`):** Computes local surface variation $\sigma_i = \frac{\lambda_0}{\lambda_0 + \lambda_1 + \lambda_2}$ on remaining unassigned mesh faces, tests bilateral PCA reflection symmetry and discrete rotational symmetry ($C_2, C_3, C_4$) via point-cloud alignment error, and outputs `CadReadinessReport`:
  - `ready_parametric` — dominated by planar/cylindrical/circular mechanical features
  - `ready_hybrid` — co-occurring parametric primitives and smooth freeform patches
  - `ready_freeform_nurbs` — smooth curved geometry unsuitable for box/cylinder decomposition
  - `mesh_fallback_only` — insufficient quality/completeness for reliable B-Rep generation

### 6.6 Hybrid AI + Traditional SfM Constraints

Feed-forward multi-view networks (such as VGGT or Pi3) predict dense depth/pointmaps directly in canonical or camera-normalized scale, whereas COLMAP solves metric-free bundle adjustment (`sfm_arbitrary_scale`). Merging them without estimating an optimal 7-DoF **Umeyama Similarity Transform** $(s, R, \mathbf{t}) \in \mathrm{Sim}(3)$ followed by ICP refinement and confidence weighting produces doubled shells and ghost surfaces. Keeping them explicitly segregated ensures reproducible engineering provenance.

### 6.7 Parametric CAD, NURBS & STEP Roadmap (Step 11+)

The reserved `cad/generators/` and `cad/exporters/` packages target the transition from recognized feature trees (`DetectedFeature` + `MeshRegionSegment` + `CadReadinessReport`) to industry-standard Boundary Representation (**B-Rep**):

- **Parametric B-Rep Engine (Planned):** OpenCASCADE / CadQuery (`OCP`) converting planar extrusions, cylindrical revolutions, and boolean hole/slot cuts into exact topological solids (`TopoDS_Shape`).
- **NURBS Hybrid Sewing (Planned):** Fitting B-Spline/NURBS patches (`Geom_BSplineSurface`) to freeform segments identified under `ready_hybrid` / `ready_freeform_nurbs` and sewing faces to tolerances before solid conversion.
- **CAD Validation & Export (Planned):** Measuring signed/RMS geometric deviation between the generated B-Rep and source mesh prior to exporting **STEP ISO 10303-21 (AP214 / AP242)**, IGES, or validated mesh fallback.

---

## 7. Known Limitations & Operational Guidelines

1. **No Dense GPU MVS in Default Local Binary:** `D:\Tools\COLMAP\COLMAP.bat` (`4.2.1` no-CUDA) executes sparse SfM cleanly on CPU, but requires either an NVIDIA GPU + CUDA COLMAP binary or CPU-capable **OpenMVS** installation (`OPENMVS_BIN_DIR`) to generate dense point clouds locally.
2. **Untextured, Reflective, or Translucent Surfaces:** Standard photogrammetry & PatchMatch MVS cannot reliably reconstruct mirror-chrome or clear/translucent surfaces without diffuse lighting, matte backgrounds, or temporary matte scanning spray.
3. **Unimplemented Planned Stages:** Parametric CAD generation (`cad/generators/`), STEP export (`cad/exporters/`), PostgreSQL/Celery persistence, and AI inference (`vggt`, `pi3`, `sam2`) are architectural interfaces/roadmaps and not yet active runtime modules.
4. **Quick Local Startup Reference:**
   - **Backend (PowerShell from root):** `.\backend\.venv\Scripts\Activate.ps1` then `uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000` (Swagger UI at `http://127.0.0.1:8000/docs`).
   - **Frontend (PowerShell from `frontend/`):** `npm run dev` (Workbench UI at `http://localhost:5173`).
   - **Test Verification:** `pytest backend/tests -v` (`53 passed`) and `npm run typecheck && npm run build`.
