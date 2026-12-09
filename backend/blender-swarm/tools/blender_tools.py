"""Blender tools exposed to the Modeler and the Texturer. Executed locally via BlenderBridge."""

from __future__ import annotations

import json
from pathlib import Path

from blender_bridge import BlenderBridge, BlenderResult, _truncate

from .base import Tool, ToolOutput, image_block


def _scene_text(res: BlenderResult) -> str:
    scene = res.data.get("scene")
    return json.dumps(scene, indent=1) if scene else "(no scene summary)"


def _compact_scene(res: BlenderResult) -> str:
    """Short summary after an exec: keeps tool results small."""
    scene = res.data.get("scene") or {}
    lines = [f"overall_bbox: {scene.get('overall_bbox')}",
             f"meshes: {scene.get('mesh_count')}, polygons: {scene.get('total_polygons')}"]
    for o in scene.get("objects", []):
        if o["type"] == "MESH":
            lines.append(f"  {o['name']}: dims {o['dimensions_m']} loc {o['location']} mats {o['materials']}")
        else:
            lines.append(f"  {o['name']} ({o['type']})")
    if scene.get("meshes_without_material"):
        lines.append(f"meshes_without_material: {scene['meshes_without_material']}")
    return "\n".join(lines)


def blender_tools(bridge: BlenderBridge, include_export: bool = False) -> list[Tool]:
    def execute(inp: dict) -> ToolOutput:
        res = bridge.execute(inp["code"], inp.get("description", "script"))
        out = []
        if res.stdout:
            out.append(f"stdout:\n{_truncate(res.stdout)}")
        if not res.ok:
            out.append(f"ERROR (scene NOT saved):\n{res.error_text()}")
            return ToolOutput.text("\n\n".join(out), is_error=True)
        out.append("Scene saved. Summary:\n" + _compact_scene(res))
        return ToolOutput.text("\n\n".join(out))

    def scene_info(_: dict) -> ToolOutput:
        res = bridge.scene_info()
        if not res.ok:
            return ToolOutput.text(res.error_text(), is_error=True)
        return ToolOutput.text(_scene_text(res))

    def render(inp: dict) -> ToolOutput:
        res = bridge.render_preview(inp.get("view", "three_quarter"), inp.get("engine", "workbench"))
        if not res.ok:
            return ToolOutput.text(res.error_text(), is_error=True)
        path = Path(res.data["path"])
        rel = path.relative_to(bridge.workspace)
        return ToolOutput([
            {"type": "text", "text": f"Render saved to {rel} (view={res.data['view']}, engine={res.data['engine']})."},
            image_block(path),
        ])

    def export(_: dict) -> ToolOutput:
        res = bridge.export()
        if not res.ok:
            return ToolOutput.text(res.error_text(), is_error=True)
        files = [str(Path(f).relative_to(bridge.workspace)) for f in res.data["files"]]
        return ToolOutput([
            {"type": "text", "text": f"Exported: {files} (preview engine: {res.data['render_engine']})\n"
                                     + _compact_scene(res)},
            image_block(bridge.workspace / "preview.png"),
        ])

    tools = [
        Tool(
            name="blender_execute",
            description=(
                "Run a Python (bpy) script in local Blender against the asset scene (scene.blend), then save it. "
                "The scene persists between calls. `bpy` is pre-imported; import bmesh/mathutils yourself. "
                "Use print() to report values. On exception the scene is NOT saved and the traceback is returned. "
                "Returns a compact scene summary (objects, dimensions in meters, materials)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Complete bpy script."},
                    "description": {"type": "string", "description": "Short label, e.g. 'create legs'."},
                },
                "required": ["code", "description"],
            },
            handler=execute,
        ),
        Tool(
            name="blender_scene_info",
            description="Full JSON summary of the scene: every object with world bbox, dimensions (m), parent, modifiers, materials, polygon count.",
            input_schema={"type": "object", "properties": {}},
            handler=scene_info,
        ),
        Tool(
            name="blender_render_preview",
            description=(
                "Render a 512px preview and return the image. Orthographic views (front = looking along +Y, "
                "side = looking along -X, top) are best to check proportions against photos; three_quarter is perspective. "
                "engine 'workbench' is fast (solid colors); 'eevee' shows real procedural materials (slower)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "view": {"type": "string", "enum": ["front", "side", "top", "three_quarter"]},
                    "engine": {"type": "string", "enum": ["workbench", "eevee"]},
                },
                "required": ["view"],
            },
            handler=render,
        ),
    ]
    if include_export:
        tools.append(Tool(
            name="blender_export",
            description="Final delivery: write asset.blend, asset.glb (glTF binary) and preview.png (EEVEE, 1024px) to the workspace root. Returns the preview image.",
            input_schema={"type": "object", "properties": {}},
            handler=export,
        ))
    return tools
