"""
Workspace tools: the shared, local "filesystem" every agent works in
(outputs/<asset>/). It plays the role the shared container filesystem plays
in the Managed Agents Deal Desk: agents don't share conversations, they share
files (photos, analysis.json, scene.blend, renders).
"""

from __future__ import annotations

import json
from pathlib import Path

from .base import IMAGE_EXTENSIONS, Tool, ToolOutput, image_block

SHAPES = {"box", "cylinder", "sphere", "cone", "torus", "custom_profile"}


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.photos_dir = self.root / "photos"
        self.analysis_path = self.root / "analysis.json"

    def resolve(self, rel: str) -> Path:
        """Resolve a path inside the workspace; refuse anything outside it."""
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError(f"Path '{rel}' is outside the workspace.")
        return p

    def photos(self) -> list[Path]:
        return sorted(p for p in self.photos_dir.glob("*") if p.suffix.lower() in IMAGE_EXTENSIONS)

    def listing(self) -> str:
        files = sorted(
            str(p.relative_to(self.root)) for p in self.root.rglob("*")
            if p.is_file() and not p.name.endswith(".blend1")
        )
        return "\n".join(files) or "(empty)"


# ----------------------------------------------------------------------
# analysis.json validation
# ----------------------------------------------------------------------

def validate_analysis(a: dict) -> list[str]:
    errors: list[str] = []
    for key in ("object", "category", "units", "overall_bbox", "parts"):
        if key not in a:
            errors.append(f"missing top-level key '{key}'")
    if a.get("units") not in (None, "m"):
        errors.append("units must be 'm' (meters)")
    bbox = a.get("overall_bbox", {})
    for k in ("w", "d", "h"):
        if not isinstance(bbox.get(k), (int, float)) or bbox.get(k, 0) <= 0:
            errors.append(f"overall_bbox.{k} must be a positive number (meters)")
    parts = a.get("parts")
    if not isinstance(parts, list) or not parts:
        errors.append("parts must be a non-empty list")
        return errors
    names = set()
    for i, part in enumerate(parts):
        where = f"parts[{i}]"
        name = part.get("name")
        if not name or not isinstance(name, str):
            errors.append(f"{where}.name is required")
        elif name in names:
            errors.append(f"{where}.name '{name}' is duplicated")
        else:
            names.add(name)
        if part.get("shape") not in SHAPES:
            errors.append(f"{where}.shape must be one of {sorted(SHAPES)}")
        if not isinstance(part.get("dimensions"), dict) or not part.get("dimensions"):
            errors.append(f"{where}.dimensions must be an object of meters")
        loc = part.get("location")
        if not (isinstance(loc, list) and len(loc) == 3):
            errors.append(f"{where}.location must be [x, y, z] in meters")
        if not isinstance(part.get("material_hint"), dict):
            errors.append(f"{where}.material_hint is required (type, color_hex, roughness)")
    for i, part in enumerate(parts):
        parent = part.get("parent")
        if parent and parent not in names:
            errors.append(f"parts[{i}].parent '{parent}' does not match any part name")
    return errors


# ----------------------------------------------------------------------
# Tools
# ----------------------------------------------------------------------

def view_image_tool(ws: Workspace) -> Tool:
    def handler(inp: dict) -> ToolOutput:
        try:
            path = ws.resolve(inp["path"])
        except ValueError as e:
            return ToolOutput.text(str(e), is_error=True)
        if not path.exists():
            return ToolOutput.text(f"No such file: {inp['path']}\nWorkspace files:\n{ws.listing()}", is_error=True)
        try:
            return ToolOutput([{"type": "text", "text": f"Image {inp['path']}:"}, image_block(path)])
        except ValueError as e:
            return ToolOutput.text(str(e), is_error=True)

    return Tool(
        name="view_image",
        description=(
            "Look at an image from the asset workspace (a source photo in photos/, or a render in "
            "renders/ or preview.png). Path is relative to the workspace root."
        ),
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "e.g. photos/01.jpg or renders/003_front_workbench.png"}},
            "required": ["path"],
        },
        handler=handler,
    )


def read_workspace_file_tool(ws: Workspace) -> Tool:
    def handler(inp: dict) -> ToolOutput:
        rel = inp.get("path") or "."
        try:
            path = ws.resolve(rel)
        except ValueError as e:
            return ToolOutput.text(str(e), is_error=True)
        if path.is_dir():
            return ToolOutput.text(f"Workspace files:\n{ws.listing()}")
        if not path.exists():
            return ToolOutput.text(f"No such file: {rel}\nWorkspace files:\n{ws.listing()}", is_error=True)
        if path.suffix.lower() in (".blend", ".glb", *IMAGE_EXTENSIONS):
            return ToolOutput.text(f"{rel} is binary; use view_image for images or blender_scene_info for the scene.", is_error=True)
        return ToolOutput.text(path.read_text()[:20_000])

    return Tool(
        name="read_workspace_file",
        description=(
            "Read a text file from the asset workspace (e.g. analysis.json, scripts/001_x.py). "
            "Pass '.' to list every file in the workspace."
        ),
        input_schema={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Path relative to the workspace root, or '.'"}},
            "required": ["path"],
        },
        handler=handler,
    )


def write_analysis_tool(ws: Workspace) -> Tool:
    def handler(inp: dict) -> ToolOutput:
        analysis = inp.get("analysis")
        if isinstance(analysis, str):
            try:
                analysis = json.loads(analysis)
            except json.JSONDecodeError as e:
                return ToolOutput.text(f"analysis is not valid JSON: {e}", is_error=True)
        if not isinstance(analysis, dict):
            return ToolOutput.text("analysis must be a JSON object.", is_error=True)
        errors = validate_analysis(analysis)
        if errors:
            return ToolOutput.text("analysis.json rejected, fix and call again:\n- " + "\n- ".join(errors), is_error=True)
        ws.analysis_path.write_text(json.dumps(analysis, indent=2, ensure_ascii=False))
        return ToolOutput.text(
            f"Saved analysis.json: {len(analysis['parts'])} parts, "
            f"bbox {analysis['overall_bbox']} m."
        )

    return Tool(
        name="write_analysis",
        description=(
            "Validate and save the structured shape analysis to analysis.json in the workspace. "
            "Follows the schema in the shape-analysis skill. Returns validation errors to fix if any."
        ),
        input_schema={
            "type": "object",
            "properties": {"analysis": {"type": "object", "description": "The full analysis object (see schema in your skill)."}},
            "required": ["analysis"],
        },
        handler=handler,
    )
