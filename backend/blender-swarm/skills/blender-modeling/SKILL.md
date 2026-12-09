---
name: blender-modeling
description: Conventions and bpy recipes for building a clean, dimensionally accurate hard-surface asset in headless Blender (4.2+/5.x) from a structured part list. Use whenever writing bpy scripts that create or edit geometry.
---

# Blender Modeling (headless bpy)

## Execution model
- Each `blender_execute` call is a **fresh Blender process** that opens `scene.blend`, runs your script, and saves. Python variables do not survive between calls — look objects up by name: `bpy.data.objects["part_seat"]`.
- No UI: `bpy.context.active_object` is valid right after a `bpy.ops.mesh.primitive_*_add` call, but prefer `bpy.data` APIs over operators that need a 3D viewport (no `bpy.ops.view3d.*`, no edit-mode selection tricks unless via bmesh).
- Build **one to three parts per call**, check the returned summary, fix, continue. Never send the whole asset in one giant script.
- Make scripts **idempotent**: delete an object with the same name before re-creating it (helper below), so a retry never duplicates geometry.

## Conventions (shared with the Analyser and Texturer)
- Units: meters, Z up, object stands on z = 0, centered on X/Y, front faces -Y.
- An Empty named `ROOT` at the origin; every part is parented to `ROOT` (or to its `parent` part from analysis.json).
- Object names: `part_<name>`; repeated parts `part_<name>_01`, `_02`... Mesh data gets the same name.
- Apply scale after sizing (`transform_apply(scale=True)`) so `obj.dimensions` and modifiers behave; keep rotation unapplied only when it carries meaning (splayed legs).
- Smooth shading + auto smooth for curved parts; bevel modifier (`width` 0.002–0.01 m, `segments` 2–3) on hard edges — real objects have no razor edges.
- Keep it light: < 50k polygons total. Cylinder `vertices` 32–48 for visible round parts, 16 for small ones.

## Helpers — paste at the top of scripts that need them

```python
import bpy, bmesh, math
from mathutils import Vector

def remove(name):
    obj = bpy.data.objects.get(name)
    if obj:
        mesh = obj.data if obj.type == "MESH" else None
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh and mesh.users == 0:
            bpy.data.meshes.remove(mesh)

def root():
    r = bpy.data.objects.get("ROOT")
    if r is None:
        r = bpy.data.objects.new("ROOT", None)
        bpy.context.scene.collection.objects.link(r)
    return r

def finish(obj, name, parent=None, smooth=False, bevel=0.0):
    obj.name = name
    obj.data.name = name
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if smooth:
        bpy.ops.object.shade_smooth()
    if bevel > 0:
        m = obj.modifiers.new("Bevel", "BEVEL")
        m.width = bevel
        m.segments = 3
        m.limit_method = "ANGLE"
    obj.parent = parent or root()
    return obj
```

Note: setting `obj.parent` directly keeps the world location only when the parent sits at the origin with identity transform (true for `ROOT`). For a part-to-part parent, keep the world matrix: `mw = obj.matrix_world.copy(); obj.parent = p; obj.matrix_world = mw`.

## Primitive recipes

```python
# Box of full size (x, y, z) centered at loc
remove("part_top")
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.74))
o = bpy.context.active_object
o.scale = (1.20, 0.80, 0.03)
finish(o, "part_top", bevel=0.003)

# Cylinder (radius, height) — axis Z
bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.18, depth=0.035, location=(0, 0, 0.73))

# Tapered leg = cone with radius1 (bottom) / radius2 (top)
bpy.ops.mesh.primitive_cone_add(vertices=24, radius1=0.016, radius2=0.013, depth=0.72, location=(0.14, 0.14, 0.36))

# Torus (footrest ring)
bpy.ops.mesh.primitive_torus_add(major_radius=0.16, minor_radius=0.008, location=(0, 0, 0.30))

# UV sphere / ellipsoid
bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.1, location=(0, 0, 0.1))
```

## Repeated parts
Prefer real copies (each with its own name) over an Array modifier when instances are rotated/mirrored around the center — the Texturer and the glTF export handle them more predictably:

```python
src = bpy.data.objects["part_leg_01"]
for i, (sx, sy) in enumerate([(-1, 1), (-1, -1), (1, -1)], start=2):
    name = f"part_leg_{i:02d}"
    remove(name)
    c = src.copy(); c.data = src.data.copy(); c.name = c.data.name = name
    c.location = (src.location.x * sx, src.location.y * sy, src.location.z)
    c.rotation_euler = (src.rotation_euler.x * sy, src.rotation_euler.y * sx, src.rotation_euler.z)
    bpy.context.scene.collection.objects.link(c)
```

## Custom profiles
- **Revolved shape** (vase, mug body, lamp base, bottle): build the half-profile as a vertex chain in the XZ plane with bmesh, then a `SCREW` modifier (`axis="Z"`, `angle=2π`, `steps=48`, `use_merge_vertices=True`), then `SOLIDIFY` for wall thickness.

```python
profile = [(0.0, 0.0), (0.04, 0.0), (0.042, 0.005), (0.04, 0.095)]  # (r, z) pairs, meters
me = bpy.data.meshes.new("part_body"); bm = bmesh.new()
verts = [bm.verts.new((r, 0, z)) for r, z in profile]
for a, b in zip(verts, verts[1:]): bm.edges.new((a, b))
bm.to_mesh(me); bm.free()
o = bpy.data.objects.new("part_body", me); bpy.context.scene.collection.objects.link(o)
s = o.modifiers.new("Screw", "SCREW"); s.axis = "Z"; s.steps = 48; s.render_steps = 48; s.use_merge_vertices = True
t = o.modifiers.new("Solidify", "SOLIDIFY"); t.thickness = 0.005
```

- **Extruded outline** (chair back, bracket, sign): 2D outline in XY with bmesh → `bmesh.ops.contextual_create` for the face → `bmesh.ops.extrude_face_region` + translate along Z, then rotate the object into place.
- **Curved tube** (handle, bent rail): a `bpy.data.curves.new(type="CURVE")` with `bevel_depth` = tube radius, then `bpy.ops.object.convert(target="MESH")` (select it first) so it exports to glTF.

## Verify every step
- Compare the returned `dimensions_m` and `overall_bbox` with analysis.json (≤ 5 % deviation); lowest point must be z ≈ 0.
- After all parts exist, call `blender_render_preview` with `front` and `side` (orthographic) and compare silhouettes against the photos; then `three_quarter`.
- Parts that should touch must not float or intersect visibly (check world_bbox min/max of neighbors).

## Common errors
- `KeyError: 'bpy_prop_collection[key]: key "X" not found'` → object name differs (Blender appends `.001` on clashes — always `remove()` first).
- Operator `poll() failed, context is incorrect` → use the bmesh/data API instead of the operator, or ensure the object is selected and active.
- Modifier changes do not show in `obj.dimensions` until evaluated — the summary returned by the tool is computed on the evaluated scene, trust it.
