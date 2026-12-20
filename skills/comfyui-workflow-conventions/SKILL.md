---
name: comfyui-workflow-conventions
description: >-
  Use when creating, renaming, organizing, or updating ComfyUI workflows in this
  workspace to follow the project's naming convention, UI/API pairing, visual
  grouping, and folder layout.
---

# ComfyUI Workflow Conventions

## Folder Organization
- `.agents/skills/prop-generate/workflows/`: All ComfyUI workflow pairs (UI + API JSON).
- `.agents/skills/prop-generate/scripts/`: Runner scripts (`comfy_client.py`, `upscale.py`, `image_to_3d.py`).

## Naming Convention
- Always keep paired **UI** and **API** files:
  - UI workflow: `<name>.json` (or `<name>_workflow.json`)
  - API workflow: `<name>_workflow_api.json`


## UI Graph Style
- Highlight model loader nodes in **red** (`"color": "#322"`, `"bgcolor": "#533"`).
- Wrap each pipeline stage in a numbered, color-coded **group box** (e.g., `1. Input Image`, `2. Upscale Model`, `3. Upscale & Resize (1K)`, `4. Output`).
- Keep node defaults aligned with locally downloaded models (e.g., `RealESRGAN_x4plus.safetensors`).
