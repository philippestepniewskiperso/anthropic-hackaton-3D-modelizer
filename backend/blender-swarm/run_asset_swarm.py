"""
Run the Blender Asset Swarm on one or more photos of an object.

    python run_asset_swarm.py photos/stool.jpg --name stool --notes "seat height 75 cm"
    python run_asset_swarm.py front.jpg side.jpg --name lamp --confirm

Everything runs locally (orchestration + Blender); only the LLM calls go to the
Anthropic API. Deliverables land in outputs/<name>/.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageOps

import config
from agent import USAGE
from agents_config import build_swarm
from blender_bridge import BlenderBridge
from tools.workspace import Workspace

MAX_IMAGE_SIDE = 1568  # larger images are downscaled by the API anyway


def prepare_photos(paths: list[Path], dest: Path) -> list[Path]:
    """Copy photos into the workspace as JPEG, auto-rotated and downscaled."""
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for i, src in enumerate(paths, start=1):
        if not src.exists():
            raise ValueError(f"Photo not found: {src}")
        try:
            img = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        except Exception as e:
            raise ValueError(f"Cannot read {src.name} ({e}). Use JPG/PNG/WEBP (convert HEIC first).")
        img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
        target = dest / f"{i:02d}.jpg"
        img.save(target, "JPEG", quality=90)
        out.append(target)
        print(f"  photo {src.name} -> {target.relative_to(dest.parent)} {img.size[0]}x{img.size[1]}")
    return out


def build_brief(name: str, ws: Workspace, notes: str = "") -> str:
    """The coordinator's opening brief (shared by the CLI and the API server)."""
    return (
        f"New job: model the object shown in the photos as a textured 3D asset named '{name}'.\n"
        f"Photos: {', '.join(str(p.relative_to(ws.root)) for p in ws.photos())}\n"
        f"User notes: {notes or '(none)'}\n"
        "Run the standard pipeline (analyser -> modeler -> texturer -> quality check) "
        "and finish with your report."
    )


def confirm_script(description: str, code: str) -> bool:
    print("\n" + "─" * 70 + f"\nBlender script: {description}\n" + "─" * 70)
    print(code)
    print("─" * 70)
    return input("Run it? [Y/n] ").strip().lower() in ("", "y", "yes", "o", "oui")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("photos", nargs="+", type=Path, help="photo(s) of the object (jpg/png/webp)")
    p.add_argument("--name", help="asset name (folder in outputs/); default: first photo's name")
    p.add_argument("--notes", default="", help='known facts, e.g. "height 90 cm, oak seat"')
    p.add_argument("--confirm", action="store_true", help="ask before running each Blender script")
    p.add_argument("--keep", action="store_true", help="keep an existing workspace instead of starting fresh")
    args = p.parse_args()

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY (environment or .env) before running.")

    name = re.sub(r"[^a-zA-Z0-9_-]+", "_", args.name or args.photos[0].stem).strip("_") or "asset"
    root = config.OUTPUTS_DIR / name
    if root.exists() and not args.keep:
        shutil.rmtree(root)
    ws = Workspace(root)

    print(f"Workspace: {ws.root}")
    try:
        prepare_photos(args.photos, ws.photos_dir)
    except ValueError as e:
        raise SystemExit(str(e))
    bridge = BlenderBridge(ws.root, confirm=confirm_script if args.confirm else None)
    print(f"Blender:   {bridge.blender}")
    print(f"Models:    coordinator={config.COORDINATOR_MODEL}  specialists={config.SPECIALIST_MODEL}\n")

    coordinator = build_swarm(ws, bridge)
    brief = build_brief(name, ws, args.notes)

    print("=== SWARM LOG ===\n")
    t0 = time.time()
    try:
        report = coordinator.run(brief)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        report = "(interrupted)"
    elapsed = time.time() - t0

    print("\n=== FINAL REPORT ===\n")
    print(report)
    (ws.root / "report.md").write_text(report + "\n")

    print("\n=== DELIVERABLES ===")
    for f in ("analysis.json", "asset.blend", "asset.glb", "preview.png", "report.md"):
        path = ws.root / f
        print(f"  [{'x' if path.exists() else ' '}] {path}")
    print(f"  scripts: {len(list(bridge.scripts_dir.glob('*.py')))}  renders: {len(list(bridge.renders_dir.glob('*.png')))}")

    print(f"\n=== USAGE ({elapsed / 60:.1f} min) ===")
    print(USAGE.report())
    sys.exit(0 if (ws.root / "asset.glb").exists() else 1)


if __name__ == "__main__":
    main()
