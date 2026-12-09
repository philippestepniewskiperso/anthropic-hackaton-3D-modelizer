---
name: shape-analysis
description: Method and output schema for turning photos of a physical object into a structured, metric part breakdown (analysis.json) that a 3D modeler can build from. Use whenever estimating shape, proportions or real-world dimensions of an object from images.
---

# Shape Analysis

## 1. Identify the object
- Name it precisely ("4-leg bar stool with round seat and footrest ring", not "stool").
- Pick a `category` (furniture, tableware, lighting, tool, container, electronics, decor, other).
- Note which views the photos show (front, side, 3/4, top) and what is hidden.

## 2. Find the scale — in this order of trust
1. **User notes** ("height 90 cm") are ground truth. Never contradict them.
2. **Reference objects in the photo** (A4 sheet 21×29.7 cm, credit card 8.56×5.4 cm, door ~2.0 m, standard brick, hand ~18 cm long, floor tiles, power socket ~8 cm).
3. **Category standards** when nothing else exists:

| Object | Typical dimensions |
|---|---|
| Dining chair | seat height 0.45 m, seat 0.42–0.48 m wide, total height 0.80–0.95 m |
| Bar stool | seat height 0.65–0.78 m, seat Ø 0.33–0.38 m |
| Dining table | height 0.74–0.76 m |
| Coffee table | height 0.40–0.45 m |
| Mug | height 0.09–0.10 m, Ø 0.08 m, handle ~0.025 m thick |
| Wine bottle | height 0.30 m, Ø 0.075 m |
| Desk lamp | height 0.35–0.55 m, base Ø 0.15–0.20 m |
| Sofa | seat height 0.42 m, depth 0.85–0.95 m |

Record which one you used in `reference_used` and set `confidence` (0–1) accordingly: user dimension ≥ 0.8, reference object ~0.6–0.7, category standard ~0.4.

## 3. Measure proportions
- Choose one **anchor dimension** (the best-known one, e.g. total height). Express every other dimension as a ratio of the anchor measured on the photo, then convert to meters.
- Correct for perspective: measure on the view where the edge is most parallel to the image plane; foreshortened edges are longer than they look.
- Prefer round, plausible manufacturing values (0.45 m, not 0.4473 m).
- Wall/panel thickness matters for modeling — always estimate it (tabletop 0.02–0.04 m, chair leg Ø 0.03–0.045 m, mug wall 0.004–0.006 m).

## 4. Decompose into parts
- One part = one rigid piece with one material that maps to a primitive (box, cylinder, sphere, cone, torus) or a `custom_profile` (lathe/revolve or extruded outline — describe the profile in `notes`).
- 3–25 parts. Merge tiny details (screws, seams) into their host part's `notes`.
- Repeated identical parts (4 legs): describe **one** with `count` and `symmetry` ("mirror_x", "mirror_xy", "radial_4"...), and give the location of the first instance.
- Hierarchy: set `parent` to the part it is attached to (or null for the base part).

## 5. Coordinate conventions (must match the Modeler)
- Meters. Z up. The object stands on the ground plane: its lowest point is at z = 0.
- Centered on the origin in X/Y. Front of the object faces **-Y** (the "front" view looks along +Y).
- `location` = center of the part's bounding box in world space.
- `dimensions` keys by shape:
  - box: `{"x", "y", "z"}` (full sizes, meters)
  - cylinder / cone: `{"radius", "height"}` (+ `"radius_top"` for a cone/tapered leg); axis along Z unless rotated
  - sphere: `{"radius"}` (+ `"scale_z"` for ellipsoids)
  - torus: `{"major_radius", "minor_radius"}`
  - custom_profile: `{"x", "y", "z"}` bounding size, plus profile description in `notes`
- `rotation_deg`: XYZ Euler in degrees (e.g. splayed legs `[8, 0, 0]`).

## 6. Material hints (for the Texturer)
For each part: `type` (wood, metal, brushed_metal, plastic, fabric, leather, glass, ceramic, rubber, stone, painted), `color_hex` sampled from a well-lit, non-reflective area of the photo, `roughness` 0–1, and `notes` (grain direction, pattern, glossy/matte, transparency).

## 7. Output schema — call `write_analysis` with exactly this shape

```json
{
  "object": "4-leg bar stool with round seat and footrest ring",
  "category": "furniture",
  "units": "m",
  "overall_bbox": {"w": 0.42, "d": 0.42, "h": 0.75},
  "confidence": 0.5,
  "reference_used": "category standard: bar stool seat height 0.75 m",
  "views_available": ["three_quarter"],
  "parts": [
    {
      "name": "seat",
      "shape": "cylinder",
      "dimensions": {"radius": 0.18, "height": 0.035},
      "location": [0, 0, 0.7325],
      "rotation_deg": [0, 0, 0],
      "parent": null,
      "count": 1,
      "symmetry": null,
      "material_hint": {"type": "wood", "color_hex": "#B07A45", "roughness": 0.45, "notes": "oak, grain along X, satin varnish"},
      "notes": "edges rounded ~5 mm"
    },
    {
      "name": "leg",
      "shape": "cone",
      "dimensions": {"radius": 0.016, "radius_top": 0.013, "height": 0.72},
      "location": [0.14, 0.14, 0.36],
      "rotation_deg": [-6, 6, 0],
      "parent": "seat",
      "count": 4,
      "symmetry": "radial_4",
      "material_hint": {"type": "metal", "color_hex": "#1E1E1E", "roughness": 0.35, "notes": "black powder-coated steel"},
      "notes": "legs splay outward ~6°"
    }
  ],
  "assumptions": ["back of the stool not visible; assumed symmetric"]
}
```

## 8. Self-check before saving
- Do the parts stack up to `overall_bbox.h`? Is the lowest part at z ≈ 0?
- Do parts that should touch actually touch (location ± half-dimension)?
- Are user-given dimensions respected exactly?
