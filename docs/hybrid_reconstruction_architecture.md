# Hybrid AI + Traditional Reconstruction Architecture (Option 1)

## Overview

`CAD_file_automation` uses **Option 1: Hybrid AI + Traditional Reconstruction**:

- **Primary / Default Engine (`colmap` — `traditional_sfm`):** COLMAP Structure-from-Motion (SfM) running CPU-only by default (`COLMAP_USE_GPU=false`), validated and active in Step 6.
- **Optional AI Reconstruction Adapters (`vggt`, `pi3` — `ai_reconstruction`):** Modular adapter stubs implementing `ReconstructionEngine`. Both are **disabled by default** (`ENABLE_VGGT_ENGINE=false`, `ENABLE_PI3_ENGINE=false`) and unimplemented in Step 6 (no PyTorch or model weights installed).
- **Optional Segmentation Design (`sam2` — `ai_segmentation`):** `SegmentationProvider` / `Sam2SegmentationAdapter` interface for future foreground isolation prior to reconstruction, **disabled by default** (`ENABLE_SAM2_SEGMENTATION=false`) and unimplemented in Step 6.
- **Point-Cloud Postprocessing Target:** Open3D (`open3d`) is designated for downstream point-cloud cleanup, alignment, and processing in subsequent steps.

## Output Distinction & Fusion Policy

Traditional SfM (`traditional_sfm`) and AI reconstruction (`ai_reconstruction`) produce outputs with fundamentally different geometric properties:

- **COLMAP (`traditional_sfm`):** Sparse camera poses and triangulated 3D points (`cameras.*`, `images.*`, `points3D.*`) in an arbitrary SfM coordinate frame (`sfm_arbitrary_scale`, `scale_calibrated=false`).
- **VGGT / Pi3 (`ai_reconstruction`):** Feed-forward dense/semi-dense 3D predictions in model-specific normalized or relative coordinate frames.

**Direct fusion is prohibited without preprocessing:** Outputs from different engines **cannot** be merged directly. Any future hybrid fusion must run through Open3D with explicit coordinate alignment, scale normalization, confidence filtering, and geometric compatibility checks (`alignment_required_for_fusion=true`).

## 6–8 GB VRAM Constraint

To support consumer GPUs with **6–8 GB VRAM**:

- `GPU_VRAM_BUDGET_GB=6.0` sets the VRAM ceiling.
- `ALLOW_CONCURRENT_GPU_MODELS=false` and `GPU_MODEL_EXECUTION_LOCK` enforce **sequential execution** so multiple GPU-heavy models (e.g., SAM 2, VGGT, Pi3) never occupy VRAM simultaneously.
- GPU memory must be released between sequential stages before invoking another GPU model.

## Commercial & Licensing Checklist

Before any commercial or company deployment, verify license compatibility for:
- COLMAP source and bundled third-party components
- Optional AI model codebases and pre-trained checkpoints (VGGT, Pi3, SAM 2)
- Any commercial redistribution constraints on model weights or outputs
