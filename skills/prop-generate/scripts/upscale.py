"""Run a ComfyUI upscale API workflow and save the upscaled image locally.

Examples:
    python .agents/skills/prop-generate/scripts/upscale.py Ref/axe.jpg
    python .agents/skills/prop-generate/scripts/upscale.py Ref/axe.jpg -w .agents/skills/prop-generate/workflows/upscale_realesrgan_workflow_api.json -o output
    python .agents/skills/prop-generate/scripts/upscale.py Ref/axe.jpg --server http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
from pathlib import Path

from comfy_client import exit_with_error, run_workflow

SKILL_DIR = Path(__file__).resolve().parent.parent
DEFAULT_WORKFLOW = SKILL_DIR / "workflows" / "upscale_realesrgan_workflow_api.json"
DEFAULT_OUTPUT = Path.cwd() / "output"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Upscale an image using a ComfyUI API workflow."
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
        help="Output directory for the upscaled image (default: output/).",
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
            name_suffix="_upscaled",
            allowed_exts=IMAGE_EXTS,
        )
    except Exception as exc:
        exit_with_error(exc)


if __name__ == "__main__":
    main()
