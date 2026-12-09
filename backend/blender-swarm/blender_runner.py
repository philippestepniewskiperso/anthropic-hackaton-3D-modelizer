"""
Runs INSIDE Blender (blender --background --python blender_runner.py -- <args>).

Never imported by the host process. One invocation = one action on scene.blend:
  exec    run a user bpy script, then save the scene
  info    print a JSON summary of the scene
  render  render a preview PNG (the scene file is NOT modified)
  export  write asset.blend, asset.glb and preview.png

Results are printed between RESULT markers so the host can parse them out of
Blender's noisy stdout.
"""

import argparse
import json
import math
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Vector

RESULT_BEGIN = "<<<SWARM_RESULT>>>"
RESULT_END = "<<<END_SWARM_RESULT>>>"


def emit(payload: dict) -> None:
    print(RESULT_BEGIN)
    print(json.dumps(payload, default=str))
    print(RESULT_END)


# --------------------------------------------------------------------------
# Scene helpers
# --------------------------------------------------------------------------

def reset_to_empty_scene() -> None:
    """Fresh scene: metric units, no default cube/camera/light."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "METERS"


def world_bbox(objects) -> tuple[Vector, Vector] | None:
    pts = []
    for obj in objects:
        if obj.type != "MESH":
            continue
        pts.extend(obj.matrix_world @ Vector(c) for c in obj.bound_box)
    if not pts:
        return None
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def r(v, n=4):
    return [round(x, n) for x in v]


def scene_summary() -> dict:
    deps = bpy.context.evaluated_depsgraph_get()
    objects = []
    total_polys = 0
    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        entry = {
            "name": obj.name,
            "type": obj.type,
            "parent": obj.parent.name if obj.parent else None,
            "location": r(obj.matrix_world.translation),
        }
        if obj.type == "MESH":
            bb = world_bbox([obj])
            ev = obj.evaluated_get(deps)
            polys = len(ev.data.polygons) if ev.data else 0
            total_polys += polys
            entry.update(
                {
                    "dimensions_m": r(obj.dimensions),
                    "world_bbox_min": r(bb[0]),
                    "world_bbox_max": r(bb[1]),
                    "materials": [s.material.name for s in obj.material_slots if s.material],
                    "modifiers": [m.type for m in obj.modifiers],
                    "polygons": polys,
                }
            )
        objects.append(entry)
    overall = world_bbox(bpy.data.objects)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    return {
        "object_count": len(objects),
        "mesh_count": len(meshes),
        "meshes_without_material": [
            o.name for o in meshes if not any(s.material for s in o.material_slots)
        ],
        "total_polygons": total_polys,
        "overall_bbox": (
            {
                "min": r(overall[0]),
                "max": r(overall[1]),
                "size_whd_m": r(overall[1] - overall[0]),
            }
            if overall
            else None
        ),
        "objects": objects,
    }


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

VIEWS = {
    # direction FROM the object TO the camera, orthographic?
    "front": (Vector((0, -1, 0)), True),
    "side": (Vector((1, 0, 0)), True),
    "top": (Vector((0, 0, 1)), True),
    "three_quarter": (Vector((1, -1.25, 0.8)).normalized(), False),
}


def sync_viewport_colors() -> None:
    """Workbench shows material.diffuse_color, not node colors: copy Base Color over."""
    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                sock = node.inputs["Base Color"]
                if not sock.is_linked:
                    mat.diffuse_color = tuple(sock.default_value)
                mat.roughness = node.inputs["Roughness"].default_value
                break


def set_engine(scene, engine: str) -> str:
    if engine == "workbench":
        scene.render.engine = "BLENDER_WORKBENCH"
        shading = scene.display.shading
        shading.light = "STUDIO"
        shading.color_type = "MATERIAL"
        shading.show_cavity = True
        sync_viewport_colors()
        return "workbench"
    if engine == "eevee":
        for name in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            try:
                scene.render.engine = name
                return "eevee"
            except TypeError:
                continue
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 32
    scene.cycles.device = "CPU"
    return "cycles"


def setup_preview_rig(view: str):
    """Add a temporary camera + lights framing all meshes. Returns created datablocks."""
    scene = bpy.context.scene
    created = []
    bb = world_bbox(bpy.data.objects)
    if bb is None:
        mn, mx = Vector((-0.5, -0.5, 0)), Vector((0.5, 0.5, 1))
    else:
        mn, mx = bb
    center = (mn + mx) / 2
    size = max((mx - mn).length, 0.01)

    direction, ortho = VIEWS.get(view, VIEWS["three_quarter"])
    cam_data = bpy.data.cameras.new("SWARM_PreviewCam")
    cam = bpy.data.objects.new("SWARM_PreviewCam", cam_data)
    scene.collection.objects.link(cam)
    created.append(cam)
    dist = size * 2.2
    cam.location = center + direction * dist
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    if view == "top":
        cam.rotation_euler = (0, 0, 0)
    cam_data.clip_end = dist * 10
    if ortho:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = size * 1.15
    else:
        cam_data.lens = 50
        cam_data.sensor_width = 36
        # fit the bounding sphere in the frame
        fov = 2 * math.atan(cam_data.sensor_width / (2 * cam_data.lens))
        cam.location = center + direction * ((size * 0.75) / math.tan(fov / 2))
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    for name, rot, energy in (
        ("SWARM_Key", (math.radians(50), 0, math.radians(30)), 3.0),
        ("SWARM_Fill", (math.radians(60), 0, math.radians(-120)), 1.0),
    ):
        ld = bpy.data.lights.new(name, "SUN")
        ld.energy = energy
        lo = bpy.data.objects.new(name, ld)
        lo.rotation_euler = rot
        scene.collection.objects.link(lo)
        created.append(lo)

    if scene.world is None:
        scene.world = bpy.data.worlds.new("SWARM_World")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.35, 0.35, 0.38, 1)
        bg.inputs["Strength"].default_value = 0.8
    return created


def render_png(path: Path, view: str, engine: str, resolution: int) -> dict:
    scene = bpy.context.scene
    setup_preview_rig(view)
    used = set_engine(scene, engine)
    scene.render.resolution_x = resolution
    scene.render.resolution_y = resolution
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        bpy.ops.render.render(write_still=True)
    except Exception:
        if used == "cycles":
            raise
        used = set_engine(scene, "cycles")
        bpy.ops.render.render(write_still=True)
    return {"path": str(path), "view": view, "engine": used, "resolution": resolution}


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------

def action_exec(args) -> dict:
    code = Path(args.user_script).read_text()
    ns = {"__name__": "__swarm__", "bpy": bpy}
    try:
        exec(compile(code, args.user_script, "exec"), ns)
    except Exception:
        return {"ok": False, "error": traceback.format_exc(limit=6), "scene": scene_summary()}
    bpy.ops.wm.save_as_mainfile(filepath=args.scene)
    return {"ok": True, "scene": scene_summary()}


def action_export(args) -> dict:
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # remove any leftover preview helpers before writing deliverables
    for obj in list(bpy.data.objects):
        if obj.name.startswith("SWARM_"):
            bpy.data.objects.remove(obj, do_unlink=True)
    blend_path = out / "asset.blend"
    glb_path = out / "asset.glb"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path), copy=True)
    bpy.ops.export_scene.gltf(filepath=str(glb_path), export_format="GLB")
    render = render_png(out / "preview.png", "three_quarter", "eevee", args.resolution)
    return {
        "ok": True,
        "files": [str(blend_path), str(glb_path), render["path"]],
        "render_engine": render["engine"],
        "scene": scene_summary(),
    }


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["exec", "info", "render", "export"])
    p.add_argument("--scene", required=True)
    p.add_argument("--new", action="store_true", help="scene file did not exist yet")
    p.add_argument("--user-script")
    p.add_argument("--out")
    p.add_argument("--out-dir")
    p.add_argument("--view", default="three_quarter")
    p.add_argument("--engine", default="workbench")
    p.add_argument("--resolution", type=int, default=512)
    args = p.parse_args(argv)

    if args.new:
        reset_to_empty_scene()

    try:
        if args.action == "exec":
            result = action_exec(args)
        elif args.action == "info":
            result = {"ok": True, "scene": scene_summary()}
        elif args.action == "render":
            result = {"ok": True, **render_png(Path(args.out), args.view, args.engine, args.resolution)}
        else:
            result = action_export(args)
    except Exception:
        result = {"ok": False, "error": traceback.format_exc(limit=6)}
    emit(result)


if __name__ == "__main__":
    main()
