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
- First fork the workflow in tmp directory so you can modify it an iterate on it
- use [scripts/image_to_3d] script to run the pipeline with the forked workflow.

### 3. Game-Ready Cleanup & Visual QA feedback (Blender)
- Create a dedicated blender project  where u render the genarated 3d asset using cycle with studio light , use the some camera view to match exactly the ref image.
- Analyze the input image to understand its geometry and detail level, then adjust parameters workflow accordingly to generate an optimized, game-ready 3D model without sacrificing visual quality.  Check if its faithful to the reference image otherwise regenerate the prop with different  parameters until u achieve the best optmized quality for a game ready assets
- Finally package glb model ,the render image , the orginal ref ,the resized image, the workflow used to generate the final prop and the blender project .

## Strict Rules:
- Do **not** hardcode overrides in the scripts to change parameters workflow
- Do **not** change the original workflow ,**always make a copy undere tmp**
