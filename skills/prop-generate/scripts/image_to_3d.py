"""Run a ComfyUI image-to-3D API workflow and save the generated 3D model locally.

Examples:
    python .agents/skills/prop-generate/scripts/image_to_3d.py output/axe_upscaled.png
    python .agents/skills/prop-generate/scripts/image_to_3d.py Ref/axe.jpg -w .agents/skills/prop-generate/workflows/3d_pixal3d_trellis2_image_to_model_workflow_api.json -o output
    python .agents/skills/prop-generate/scripts/image_to_3d.py Ref/axe.jpg --server http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
from pathlib import Path

from comfy_client import exit_with_error, run_workflow

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_WORKFLOW = SKILL_DIR / "workflows" / "3d_pixal3d_trellis2_image_to_model_workflow_api.json"
DEFAULT_OUTPUT = Path.cwd() / "output"
MODEL_EXTS = {".glb", ".gltf", ".obj", ".fbx", ".stl", ".usdz", ".ply"}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate a 3D model from an image using a ComfyUI API workflow."
    )
    parser.add_argument("image", type=Path, help="Path to the input image.")
    parser.add_argument(
        "-w",
        "--workflow",
        type=Path,
        default=DEFAULT_WORKFLOW,
        help=f"Path to ComfyUI API workflow JSON (default: {DEFAULT_WORKFLOW.name}).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Output directory for the downloaded 3D model (default: output/).",
    )
    parser.add_argument(
        "--server",
        default=None,
        help="ComfyUI server URL (auto-detects http://127.0.0.1:8000 or :8188 if omitted).",
    )
    args = parser.parse_args()

    try:
        run_workflow(
            image_path=args.image,
            workflow_path=args.workflow,
            output_dir=args.output,
            server=args.server,
            allowed_exts=MODEL_EXTS,
        )
    except Exception as exc:
        exit_with_error(exc)


if __name__ == "__main__":
    main()
