---
name: prop-generate
description: >-
  Use when the user asks to generate game-ready 3D prop from a
  reference image.
---

# Prop Generation Workflow

Generate a game-ready 3D prop (`.glb`) from a reference image using local ComfyUI API `. 

## Prerequisites
- Read [config](./config) 

## Steps

### 1. Check Reference Image Resolution
- Local 3D AI models require  1K input resolution . Run [scripts/upscale.py](./scripts/upscale.py) to resize the image to 1K before processing.

### 2. Generate 3D Prop (Image-to-3D)
- First fork the official default workflow ([workflows/3d_hunyuan3d_v2.1_pbr_game_ready_workflow_api.json](./workflows/3d_hunyuan3d_v2.1_pbr_game_ready_workflow_api.json)) into a `tmp` directory so you can modify and iterate on it safely.
- Use [scripts/image_to_3d.py](./scripts/image_to_3d.py) to run the pipeline with the forked workflow.

### 3. Game-Ready Cleanup & Visual QA feedback (Blender)
- Use the **Prop Lookdev & PBR Bench** Blender add-on ([blender/prop_bench_addon.py](./blender/prop_bench_addon.py)) and studio bench (`blender_prop_test/prop_test_bench.blend`, Cycles + 3-point studio lighting + Chrome/Satin/Matte calibration spheres).
  - Load the generated `.glb` via the add-on's `clear_and_load_glb(...)` (or **`Load New GLB Prop`** in `N → Prop Bench`), which auto-centers, grounds at `Z=0`, normalizes height to `1.0m`, and wires non-destructive PBR inspection + live toggle/tuning nodes.
  - Render all **6 PBR verification channels** (`Beauty`, `Albedo`, `Roughness`, `Metallic`, `AO`, `Normal`) using the add-on's **`Render All 6 PBR Channels`** operator (`propbench.render_all_channels`) and match the camera view to the reference image.
  - Use the sidebar **`Prop Bench`** panel to isolate each channel unlit, toggle individual maps live via the **eye icons** beside each map, and verify material response with the **PBR Material Controls** (`Roughness Contrast / Min / Max`, `Albedo Brightness / Saturation`, `Normal Strength`, `AO Strength`, `Metallic Boost`).
- Analyze the reference image and all 6 rendered PBR passes to verify geometry, baking, and material fidelity:
  - For **thin-walled/hollow props** (e.g. metal tubs, buckets, open boxes), lower `BakeNormalMapFromMesh.cage_distance` (`0.01–0.02`) and bump `VAEDecodeHunyuan3D.octree_resolution` to `384` if thin walls pinch or bleed.
  - For **solid/chunky props**, `octree_resolution: 256` and `cage_distance: 0.05–0.08` are good defaults.
  - Iterate on the forked workflow parameters until geometry, normal/AO bakes, and PBR roughness/metallic separation are faithful and game-ready.
- Finally package the `.glb` model, the rendered PBR passes/contact sheet, the original ref, the resized image, the workflow used to generate the final prop, and the Blender project.

## Strict Rules:
- Do **not** hardcode overrides in the scripts to change parameters workflow
- Do **not** change the original workflow ,**always make a copy undere tmp**
