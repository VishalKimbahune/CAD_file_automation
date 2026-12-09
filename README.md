# CAD_file_automation

## Project Objective

Convert multiple images and videos of physical objects into 3D reconstructions and editable parametric CAD models, with STEP export.

## Technology Stack Overview

- **Frontend:** Web application UI for media upload, reconstruction tracking, 3D preview, and CAD export (`frontend/`)
- **Backend:** Python API server orchestrating ingestion, reconstruction pipelines, geometry processing, and CAD generation (`backend/`)
- **3D Reconstruction:** Photogrammetry and multi-view reconstruction pipeline (`reconstruction/` — COLMAP, point cloud, and mesh stages)
- **Geometry Processing:** Mesh cleanup, feature extraction, and geometric fitting (`geometry/`)
- **Parametric CAD & Export:** Parametric CAD model generation and STEP file exporters (`cad/`)
- **Storage:** Local workspace for uploaded media, intermediate artifacts, and generated outputs (`storage/`)

## Main Folder Structure

```text
CAD_file_automation/
├── frontend/                  # Web frontend application
├── backend/                   # Python backend API and services
│   ├── app/
│   │   ├── api/               # API route handlers
│   │   ├── core/              # Core configuration and shared utilities
│   │   ├── models/            # Data models
│   │   ├── schemas/           # Request/response schemas
│   │   ├── services/          # Pipeline orchestration services
│   │   └── main.py            # Application entry point
│   ├── tests/                 # Backend unit and integration tests
│   └── requirements.txt       # Python dependency list
├── reconstruction/            # 3D reconstruction modules
│   ├── colmap/                # Structure-from-Motion / MVS integration
│   ├── pointcloud/            # Point cloud processing
│   └── mesh/                  # Surface reconstruction and mesh handling
├── geometry/                  # Geometric analysis and feature fitting
├── cad/                       # Parametric CAD modeling and export
│   ├── generators/            # Parametric CAD model generators
│   └── exporters/             # STEP and CAD format exporters
├── storage/                   # Runtime inputs and generated outputs
├── docs/                      # Project documentation
├── .env.example               # Example environment configuration
├── .gitignore                 # Git ignore rules
└── README.md                  # Project overview
```

## Backend Setup & Usage (PowerShell)

### 1. Activate the Virtual Environment

From the repository root (`D:\CAD_file_automation`):

```powershell
.\backend\.venv\Scripts\Activate.ps1
```

### 2. Start the FastAPI Server

With the virtual environment activated:

```powershell
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Access Swagger Documentation

Once the server is running, open:

- Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI Schema: `http://127.0.0.1:8000/openapi.json`
- Health Check: `http://127.0.0.1:8000/health`

### 4. Run Backend Tests

With the virtual environment activated from the repository root:

```powershell
pytest backend/tests -v
```

## Projects & Media Upload API

### Project Endpoints

- `POST /api/v1/projects` — Create a new UUID-isolated project (optional JSON body: `{"name": "...", "description": "..."}`)
- `GET /api/v1/projects` — List existing projects and their upload counts
- `GET /api/v1/projects/{project_id}` — Retrieve details for a single project

### Upload Endpoints

- `POST /api/v1/projects/{project_id}/uploads` — Upload one or more images/videos (`multipart/form-data` field `files`)
- `GET /api/v1/projects/{project_id}/uploads` — List uploaded file metadata for a project
- `DELETE /api/v1/projects/{project_id}/uploads/{file_id}` — Delete an uploaded file and its metadata entry

### Supported Formats & Limits

- **Images:** `.jpg`, `.jpeg`, `.png`, `.webp`
- **Videos:** `.mp4`, `.mov`, `.avi`
- **Maximum file size per file:** 100 MB (`MAX_UPLOAD_FILE_SIZE_BYTES=104857600`)
- **Maximum files per request:** 50 (`MAX_UPLOAD_FILES_PER_REQUEST=50`)

### Example `curl` Workflow

Create a project:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/projects \
  -H "Content-Type: application/json" \
  -d "{\"name\":\"Bracket Scan\",\"description\":\"Multi-view capture\"}"
```

Upload multiple images and a video using the returned `project_id`:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/projects/<PROJECT_ID>/uploads \
  -F "files=@photo1.jpg" \
  -F "files=@photo2.png" \
  -F "files=@turntable.mp4"
```

### Storage Directory Structure

```text
storage/
  projects/
    {project_id}/
      uploads/
        images/
        videos/
      metadata/
        project.json
        uploads.json
```

### Testing in Swagger UI

1. Start the server (`uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000`).
2. Open `http://127.0.0.1:8000/docs`.
3. Expand `POST /api/v1/projects` -> **Try it out** -> **Execute** and copy `project_id` from the response.
4. Expand `POST /api/v1/projects/{project_id}/uploads` -> **Try it out**, paste `project_id`, select one or more image/video files under `files`, and click **Execute**.
5. Use `GET /api/v1/projects/{project_id}/uploads` and `DELETE /api/v1/projects/{project_id}/uploads/{file_id}` to inspect or remove uploaded media.

## COLMAP Structure-from-Motion (SfM) Reconstruction

### Role of COLMAP

COLMAP performs sparse Structure-from-Motion (SfM) on prepared project images and extracted video frames:
1. **Feature Extraction** (`feature_extractor`) — detects SIFT keypoints across views
2. **Feature Matching** (`exhaustive_matcher`) — matches keypoints across overlapping image pairs
3. **Sparse Mapping** (`mapper`) — estimates camera poses and triangulates a sparse 3D point cloud

### Windows Installation Instructions

1. Download an official prebuilt Windows release of COLMAP from the official COLMAP GitHub Releases (`https://github.com/colmap/colmap/releases`).
2. Extract the archive (for example to `C:\Tools\COLMAP\`).
3. Either add the extracted folder containing `colmap.exe` (or `COLMAP.bat`) to your Windows `PATH`, or configure `COLMAP_EXECUTABLE` in `.env` (for example `COLMAP_EXECUTABLE=C:\Tools\COLMAP\COLMAP.bat` or `colmap` when on `PATH`).

### CPU-Only Configuration

By default, the backend runs COLMAP strictly in CPU mode (`COLMAP_USE_GPU=false`) without CUDA or PyTorch:

```ini
COLMAP_EXECUTABLE=colmap
COLMAP_WORKSPACE_DIR=./reconstruction/colmap
COLMAP_USE_GPU=false
COLMAP_MAX_IMAGE_SIZE=1600
COLMAP_VIDEO_FRAME_INTERVAL=1.0
COLMAP_MAX_VIDEO_FRAMES=30
COLMAP_MIN_IMAGES=3
COLMAP_NUM_THREADS=4
COLMAP_PROCESS_TIMEOUT_SECONDS=300
```

### Checking COLMAP Availability & Running a Reconstruction

- **Check COLMAP availability:** `GET /api/v1/system/colmap-status`
- **Check hybrid engines & VRAM policy:** `GET /api/v1/system/engines`
- **Start a reconstruction job:** `POST /api/v1/projects/{project_id}/reconstructions` (returns `202 Accepted` with `job_id`, defaults to `colmap`)
- **List project reconstruction jobs:** `GET /api/v1/projects/{project_id}/reconstructions`
- **Monitor job progress:** `GET /api/v1/projects/{project_id}/reconstructions/{job_id}`
- **Fetch validated sparse result:** `GET /api/v1/projects/{project_id}/reconstructions/{job_id}/result`

### Hybrid Architecture (Option 1) & Optional AI Engines

- `CAD_file_automation` uses **COLMAP** (`traditional_sfm`) as the primary, default reconstruction engine and Open3D for subsequent point-cloud processing.
- Modular adapter interfaces exist for optional AI reconstruction engines (**VGGT**, **Pi3**) and optional **SAM 2** segmentation, all **disabled by default** (`ENABLE_VGGT_ENGINE=false`, `ENABLE_PI3_ENGINE=false`, `ENABLE_SAM2_SEGMENTATION=false`) with no PyTorch or model weights installed in Step 6.
- Traditional SfM and AI-based reconstruction outputs are tracked separately (`engine`, `engine_kind`, `coordinate_frame`, `scale_calibrated`) and **cannot be directly fused** without alignment, scale normalization, and compatibility checks.
- GPU-heavy models are constrained by `GPU_VRAM_BUDGET_GB=6.0` (6–8 GB target) and `ALLOW_CONCURRENT_GPU_MODELS=false` to prevent simultaneous VRAM contention.
- Verify all model and checkpoint licenses before any commercial deployment (see [hybrid_reconstruction_architecture.md](docs/hybrid_reconstruction_architecture.md)).

## Point Cloud, Mesh & Feature Recognition Endpoints (Steps 7–9)

- **Point-Cloud Processing (Open3D):**
  - `POST /api/v1/projects/{project_id}/point-clouds` — Process `.ply`/`.pcd`/`.xyz` clouds (voxel downsampling, outlier removal, normal estimation)
  - `GET /api/v1/projects/{project_id}/point-clouds` / `/{job_id}` / `/{job_id}/output`
- **Mesh Reconstruction & Optimization:**
  - `GET /api/v1/system/mesh-algorithms` — List verified meshers (`poisson`, `ball_pivoting`, `alpha_shape`)
  - `POST /api/v1/projects/{project_id}/meshes` — Reconstruct & validate mesh from Step 7 job or uploaded point cloud
  - `GET /api/v1/projects/{project_id}/meshes` / `/{job_id}` / `/{job_id}/output`
- **Geometric Understanding & Feature Recognition:**
  - `POST /api/v1/projects/{project_id}/features` — Analyze a completed Step 8 mesh for planes, cylinders, circular holes, slots/grooves, stepped shafts, curvature, symmetry, and CAD readiness
  - `GET /api/v1/projects/{project_id}/features` / `/{job_id}` / `/{job_id}/report`
  - See [geometric_feature_recognition.md](docs/geometric_feature_recognition.md) for architecture, confidence rules, and CAD-readiness routing.

## Frontend Workbench Setup & Startup (PowerShell)

From `D:\CAD_file_automation\frontend`:

1. Install dependencies:

```powershell
npm install
```

2. Configure environment (`frontend/.env` from `frontend/.env.example`):

```ini
VITE_API_BASE_URL=http://127.0.0.1:8000
```

3. Start the Vite development server (with the FastAPI backend running on `127.0.0.1:8000`):

```powershell
npm run dev
```

4. Build for production:

```powershell
npm run build
```

### Input Requirements & Sparse Reconstruction Limitations

- **Recommended inputs:** At least 3+ sharp, well-exposed photographs (typically 15–40+ overlapping views for real physical objects) or steady orbital video frames.
- **Capture quality:** Reliable SfM requires sufficient overlap between consecutive views, stable lighting, textured non-uniform surfaces, and minimal specular reflections or transparent surfaces.
- **Limitations:** Sparse SfM outputs camera poses and a sparse 3D point cloud only (`cameras.*`, `images.*`, `points3D.*`). It is **not** a dense point cloud, watertight mesh, or engineering-accurate parametric CAD/STEP model.
