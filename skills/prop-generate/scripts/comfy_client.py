"""Minimal, zero-dependency ComfyUI API workflow runner.

Workflow API JSON files are the single source of truth for all model and
generation parameters. This module only handles:
  1. Connecting to ComfyUI (auto-detecting port 8000 or 8188)
  2. Uploading the input image and injecting it into the LoadImage node
  3. Queueing the workflow and waiting for completion
  4. Downloading saved output files to a local directory
"""

from __future__ import annotations

import json
import mimetypes
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

DEFAULT_SERVERS = ("http://127.0.0.1:8000", "http://127.0.0.1:8188")


def _http_json(url: str, data: bytes | None = None, headers: dict[str, str] | None = None, timeout: float = 30.0) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ComfyUI HTTP {exc.code} at {url}: {body}") from exc


def resolve_server(server: str | None) -> str:
    if server:
        return server.rstrip("/")
    for candidate in DEFAULT_SERVERS:
        try:
            _http_json(f"{candidate}/system_stats", timeout=2.0)
            return candidate
        except Exception:
            continue
    tried = ", ".join(DEFAULT_SERVERS)
    raise RuntimeError(
        f"Could not reach ComfyUI at {tried}. Start ComfyUI or pass --server http://host:port"
    )


def upload_image(server: str, image_path: Path) -> str:
    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")

    boundary = f"----ComfyBoundary{uuid.uuid4().hex}"
    mime_type = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
    file_bytes = image_path.read_bytes()

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8") + file_bytes + (
        f"\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="overwrite"\r\n\r\n'
        f"true\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")

    result = _http_json(
        f"{server}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        timeout=60.0,
    )
    name = result["name"]
    subfolder = result.get("subfolder")
    return f"{subfolder}/{name}" if subfolder else name


def inject_input_image(workflow: dict, uploaded_name: str) -> dict:
    load_nodes = [
        node_id
        for node_id, node in workflow.items()
        if isinstance(node, dict) and node.get("class_type") == "LoadImage"
    ]
    if not load_nodes:
        raise ValueError("Workflow API JSON has no 'LoadImage' node.")
    for node_id in load_nodes:
        workflow[node_id].setdefault("inputs", {})["image"] = uploaded_name
    return workflow


def queue_and_wait(server: str, workflow: dict, poll_interval: float = 2.0) -> dict:
    payload = json.dumps({"prompt": workflow, "client_id": uuid.uuid4().hex}).encode("utf-8")
    queued = _http_json(
        f"{server}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"},
        timeout=30.0,
    )
    prompt_id = queued["prompt_id"]
    print(f"Queued prompt {prompt_id} on {server}...")

    start = time.monotonic()
    while True:
        history = _http_json(f"{server}/history/{prompt_id}", timeout=30.0)
        if prompt_id in history:
            entry = history[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                messages = status.get("messages", [])
                raise RuntimeError(f"ComfyUI execution failed: {messages}")
            elapsed = time.monotonic() - start
            print(f"Completed in {elapsed:.1f}s.")
            return entry
        time.sleep(poll_interval)


def _iter_saved_outputs(history_entry: dict) -> list[dict]:
    found: list[dict] = []
    for node_output in history_entry.get("outputs", {}).values():
        if not isinstance(node_output, dict):
            continue
        for value in node_output.values():
            if not isinstance(value, list):
                continue
            for item in value:
                if (
                    isinstance(item, dict)
                    and item.get("type") == "output"
                    and item.get("filename")
                ):
                    found.append(item)
    return found


def download_outputs(
    server: str,
    history_entry: dict,
    output_dir: Path,
    base_name: str,
    allowed_exts: set[str] | None = None,
) -> list[Path]:
    items = _iter_saved_outputs(history_entry)
    if allowed_exts:
        filtered = [i for i in items if Path(i["filename"]).suffix.lower() in allowed_exts]
        if filtered:
            items = filtered

    if not items:
        raise RuntimeError("Workflow completed, but no saved output files were found in ComfyUI history.")

    output_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[Path] = []

    for idx, item in enumerate(items, start=1):
        params = urllib.parse.urlencode(
            {
                "filename": item["filename"],
                "subfolder": item.get("subfolder", ""),
                "type": item.get("type", "output"),
            }
        )
        ext = Path(item["filename"]).suffix
        out_name = f"{base_name}{ext}" if len(items) == 1 else f"{base_name}_{idx}{ext}"
        dest = output_dir / out_name

        with urllib.request.urlopen(f"{server}/view?{params}", timeout=120.0) as resp:
            dest.write_bytes(resp.read())
        saved_paths.append(dest)
        print(f"Saved: {dest}")

    return saved_paths


def run_workflow(
    image_path: Path,
    workflow_path: Path,
    output_dir: Path,
    server: str | None = None,
    name_suffix: str = "",
    allowed_exts: set[str] | None = None,
) -> list[Path]:
    if not workflow_path.is_file():
        raise FileNotFoundError(f"Workflow API JSON not found: {workflow_path}")

    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    if "nodes" in workflow and isinstance(workflow["nodes"], list):
        raise ValueError(
            f"{workflow_path.name} is a ComfyUI UI workflow, not an API workflow. "
            "Pass a *_workflow_api.json file instead."
        )

    base_url = resolve_server(server)
    print(f"Using ComfyUI server: {base_url}")
    print(f"Uploading image: {image_path}")
    uploaded_name = upload_image(base_url, image_path)

    inject_input_image(workflow, uploaded_name)
    history_entry = queue_and_wait(base_url, workflow)

    base_name = f"{image_path.stem}{name_suffix}"
    return download_outputs(
        base_url,
        history_entry,
        output_dir=output_dir,
        base_name=base_name,
        allowed_exts=allowed_exts,
    )


def exit_with_error(err: Exception) -> None:
    print(f"Error: {err}", file=sys.stderr)
    sys.exit(1)
