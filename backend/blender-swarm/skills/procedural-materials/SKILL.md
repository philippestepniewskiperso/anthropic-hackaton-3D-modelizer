---
name: procedural-materials
description: Node-tree recipes for realistic procedural PBR materials in Blender (wood, metal, plastic, fabric, leather, glass, ceramic, rubber, stone, paint) built with bpy, plus rules to keep them glTF-export friendly. Use whenever creating or assigning materials to parts of a 3D asset.
---

# Procedural Materials (bpy, Principled BSDF)

## Rules
- One material per part: name it `MAT_<part name>` (repeated parts like `part_leg_01..04` share `MAT_leg`).
- **Always set Principled `Base Color`, `Roughness` and `Metallic` default values** to the target look, even when you also plug textures in: glTF export and Workbench previews fall back to those values when procedural nodes can't be exported.
- Use **Object** (or **Generated**) texture coordinates → Mapping node; scale the Mapping so features have real-world size (wood rings ~5–10 mm apart, fabric weave ~1–2 mm). No UV unwrapping needed.
- Clear existing slots before assigning: `obj.data.materials.clear(); obj.data.materials.append(mat)`.
- Convert hex colors from analysis.json to linear RGB (`srgb_to_linear` below) — Blender node colors are linear.
- Check the result with `blender_render_preview(view="three_quarter", engine="eevee")` — Workbench only shows flat base colors.

## Helpers

```python
import bpy

def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def hex_rgba(h):
    h = h.lstrip("#")
    return tuple(srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)) + (1.0,)

def new_material(name):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial"); out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled"); bsdf.location = (300, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf

def coords(nt, scale=(1, 1, 1), rotation=(0, 0, 0)):
    tc = nt.nodes.new("ShaderNodeTexCoord"); tc.location = (-900, 0)
    mp = nt.nodes.new("ShaderNodeMapping"); mp.location = (-700, 0)
    mp.inputs["Scale"].default_value = scale
    mp.inputs["Rotation"].default_value = rotation
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    return mp.outputs["Vector"]

def assign(mat, *object_names):
    for n in object_names:
        o = bpy.data.objects[n]
        o.data.materials.clear()
        o.data.materials.append(mat)

def color_ramp(nt, a, b, loc=(-150, 0)):
    cr = nt.nodes.new("ShaderNodeValToRGB"); cr.location = loc
    cr.color_ramp.elements[0].color = a
    cr.color_ramp.elements[1].color = b
    return cr
```

## Recipes (Blender 4.x/5.x socket names)

### Wood (grain along X)
```python
mat, nt, bsdf = new_material("MAT_seat")
base = hex_rgba("#B07A45"); dark = tuple(c * 0.55 for c in base[:3]) + (1,)
v = coords(nt, scale=(1, 12, 12))                       # stretch along X = long grain
wave = nt.nodes.new("ShaderNodeTexWave"); wave.location = (-500, 0)
wave.wave_type = "RINGS"; wave.inputs["Scale"].default_value = 2.0
wave.inputs["Distortion"].default_value = 6.0; wave.inputs["Detail"].default_value = 3.0
nt.links.new(v, wave.inputs["Vector"])
noise = nt.nodes.new("ShaderNodeTexNoise"); noise.location = (-500, -250)
noise.inputs["Scale"].default_value = 40.0
nt.links.new(v, noise.inputs["Vector"])
mix = nt.nodes.new("ShaderNodeMath"); mix.operation = "MULTIPLY_ADD"; mix.location = (-300, 0)
nt.links.new(wave.outputs["Fac"], mix.inputs[0]); mix.inputs[1].default_value = 0.8
nt.links.new(noise.outputs["Fac"], mix.inputs[2])
cr = color_ramp(nt, dark, base)
nt.links.new(mix.outputs[0], cr.inputs["Fac"])
nt.links.new(cr.outputs["Color"], bsdf.inputs["Base Color"])
bsdf.inputs["Base Color"].default_value = base
bsdf.inputs["Roughness"].default_value = 0.45
bump = nt.nodes.new("ShaderNodeBump"); bump.location = (100, -300); bump.inputs["Strength"].default_value = 0.08
nt.links.new(mix.outputs[0], bump.inputs["Height"]); nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
assign(mat, "part_seat")
```

### Metal (painted/powder-coated, raw, brushed)
```python
mat, nt, bsdf = new_material("MAT_leg")
bsdf.inputs["Base Color"].default_value = hex_rgba("#B8B8BC")
bsdf.inputs["Metallic"].default_value = 1.0          # 0.0 for powder-coated / painted metal
bsdf.inputs["Roughness"].default_value = 0.3
# brushed: anisotropic streaks via stretched noise driving roughness
v = coords(nt, scale=(1, 1, 400))
n = nt.nodes.new("ShaderNodeTexNoise"); n.inputs["Scale"].default_value = 3.0; nt.links.new(v, n.inputs["Vector"])
rmap = nt.nodes.new("ShaderNodeMapRange"); rmap.inputs["To Min"].default_value = 0.22; rmap.inputs["To Max"].default_value = 0.38
nt.links.new(n.outputs["Fac"], rmap.inputs["Value"]); nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])
```

### Plastic / painted surface
Base Color from hex, `Metallic` 0, `Roughness` 0.3 (glossy) – 0.6 (matte). Optional fine noise bump (`Scale` 300, `Strength` 0.02) for an injection-molded texture. Set `Coat Weight` 0.3 for lacquered paint.

### Fabric / upholstery
```python
mat, nt, bsdf = new_material("MAT_cushion")
base = hex_rgba("#3D4A5C")
v = coords(nt, scale=(1, 1, 1))
wv = nt.nodes.new("ShaderNodeTexWave"); wv.inputs["Scale"].default_value = 400.0; wv.bands_direction = "X"
wv2 = nt.nodes.new("ShaderNodeTexWave"); wv2.inputs["Scale"].default_value = 400.0; wv2.bands_direction = "Y"
for w in (wv, wv2): nt.links.new(v, w.inputs["Vector"])
mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
nt.links.new(wv.outputs["Fac"], mul.inputs[0]); nt.links.new(wv2.outputs["Fac"], mul.inputs[1])
cr = color_ramp(nt, tuple(c * 0.7 for c in base[:3]) + (1,), base)
nt.links.new(mul.outputs[0], cr.inputs["Fac"]); nt.links.new(cr.outputs["Color"], bsdf.inputs["Base Color"])
bsdf.inputs["Base Color"].default_value = base
bsdf.inputs["Roughness"].default_value = 0.85
bsdf.inputs["Sheen Weight"].default_value = 0.5
```

### Leather
Base Color from hex, Roughness 0.5, Voronoi texture (`Scale` 250, feature `F1`) → Bump (`Strength` 0.15, `Distance` 0.001) → Normal. `Coat Weight` 0.15.

### Glass
`Transmission Weight` 1.0, `Roughness` 0.02–0.05, `IOR` 1.45, Base Color near-white (or tinted). In the material settings: `mat.surface_render_method = "BLENDED"` (EEVEE) if it renders black.

### Ceramic / porcelain
Base Color from hex, Roughness 0.15, `Coat Weight` 0.6, `Coat Roughness` 0.05. Matte stoneware: Roughness 0.6, no coat, tiny noise bump.

### Rubber
Roughness 0.85, Metallic 0, dark Base Color, optional noise bump `Strength` 0.05.

### Stone / concrete
Noise texture (`Scale` 20, `Detail` 8) + Voronoi (`Scale` 60) mixed → ColorRamp between two greys → Base Color; same mix → Bump `Strength` 0.2; Roughness 0.8.

## Final checks
- `blender_scene_info` → `meshes_without_material` must be empty.
- Render `three_quarter` in EEVEE and compare colors with the photos (`view_image` on photos/…). Adjust Base Color brightness first — most mismatches are value (light/dark), not hue.
