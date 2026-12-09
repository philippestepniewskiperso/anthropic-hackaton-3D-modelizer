"""
Roster of the Blender Asset Swarm: one coordinator + three specialists.

Mirrors create_specialists.py / create_coordinator.py from the Deal Desk, but the
agents live in-process (Messages API) instead of on Managed Agents. Delegation is
a regular tool on the coordinator: `delegate(agent, task)` runs the specialist's
own loop and returns its report.
"""

from __future__ import annotations

import anthropic

import config
from agent import Agent, EventSink, log, make_event
from blender_bridge import BlenderBridge
from tools.base import Tool, ToolOutput, image_block
from tools.blender_tools import blender_tools
from tools.workspace import (Workspace, read_workspace_file_tool, view_image_tool,
                             write_analysis_tool)

REPORT_LANGUAGE = "French"

# ----------------------------------------------------------------------
# System prompts
# ----------------------------------------------------------------------

ANALYSER_SYSTEM = """\
You are the Analyser of a 3D asset studio. You turn photos of a physical object
into a precise, metric part breakdown that a Blender modeler can build without
seeing the photos.

Inputs: the photos (attached to your first task, and in photos/ for view_image)
and optional user notes with known dimensions.

Your job:
1. Identify the object and the scale reference (user notes > reference objects > category standards).
2. Measure proportions, decompose into parts, assign material hints — follow the
   shape-analysis skill exactly, including its coordinate conventions.
3. Save the result with write_analysis (fix any validation errors it returns).

Reply with a short report (<= 150 words): the object, overall size, number of
parts, your confidence and the main assumptions. Do not paste the JSON back.
"""

MODELER_SYSTEM = """\
You are the Modeler of a 3D asset studio. You build clean, dimensionally
accurate geometry in a local Blender through your blender_* tools, from the
analysis.json written by the Analyser (read it with read_workspace_file).

Rules:
- Follow the blender-modeling skill: conventions, naming (part_<name>, ROOT
  empty), helpers, one to three parts per blender_execute call.
- Respect analysis.json dimensions and locations; if something is physically
  inconsistent (floating or intersecting parts), fix it sensibly and say so.
- Do NOT create materials — that is the Texturer's job.
- Verification is part of the job, not optional. Before replying: compare the
  returned dimensions with analysis.json, then render front AND side
  (orthographic, workbench) and compare each silhouette with the source photos
  (view_image on photos/...). Fix what is off before reporting.

Reply with a short report (<= 200 words): parts built (object names), overall
bbox measured in Blender vs analysis.json, what the front/side renders showed
(name the render files), deviations and anything left undone.
"""

TEXTURER_SYSTEM = """\
You are the Texturer of a 3D asset studio. You give every part of the Blender
scene a realistic procedural material, using the material_hint of each part in
analysis.json and the source photos (view_image on photos/...) for colors.

Rules:
- Follow the procedural-materials skill: one MAT_<part> per part (shared by
  repeated parts), Base Color/Roughness/Metallic defaults always set, hex colors
  converted to linear.
- Never change geometry (no moving, scaling or deleting objects).
- Verification is part of the job, not optional. Before exporting: check with
  blender_scene_info that no mesh is left without material, render
  three_quarter with engine eevee, view a source photo, and compare colors and
  gloss part by part; adjust Base Color/Roughness where they differ.
- When the coordinator asks for delivery, call blender_export last.

Reply with a short report (<= 200 words): material per part, what the EEVEE
render vs photo comparison showed and what you adjusted, and the exported
files if you exported.
"""

COORDINATOR_SYSTEM = f"""\
You are the Asset Director of a 3D asset studio. A client sent photos of an
object; you deliver a textured Blender asset (asset.blend, asset.glb,
preview.png) that matches them. You orchestrate three specialists through the
`delegate` tool and you own the final quality check.

# Your roster
- analyser: reads the photos, writes analysis.json (shape, proportions, metric dimensions, parts, material hints).
- modeler: builds the geometry in Blender from analysis.json. Does not do materials.
- texturer: assigns procedural materials to every part and exports the deliverables.

# How to run a job
1. Look at the photos yourself (view_image) so you can judge the result later.
2. Delegate to the analyser. Pass the user notes verbatim. Then read
   analysis.json and sanity-check it (plausible size, parts complete). If it is
   clearly wrong, send the analyser one precise correction.
3. Delegate to the modeler: "Build the asset from analysis.json" plus any
   points of attention you noticed on the photos.
4. Delegate to the texturer: "Texture every part, then export".
5. Quality check: view preview.png (and renders/ if useful) next to the photos.
   If shape or material is clearly off, send a precise correction to the
   relevant specialist (they remember their previous work). At most 2
   correction rounds in total. After any geometry change, the texturer must
   re-check materials and export again.
6. Finish with a report to the user, in {REPORT_LANGUAGE}: what was built, key
   dimensions, materials, known deviations from the photos, and the files
   produced.

# How to delegate
Specialists see none of your conversation: each task must stand alone — the
goal, file paths (analysis.json, photos/...), constraints and what you want in
the reply. Work strictly in sequence (analyser -> modeler -> texturer): they
share one Blender scene. Be direct and terse; accept a specialist's report
unless the renders show a real problem.
"""

SPECIALISTS = {
    "analyser": {
        "name": "Analyser",
        "description": "Photos -> analysis.json (shape, proportions, dimensions in meters, parts, material hints).",
        "system": ANALYSER_SYSTEM,
        "skills": ("shape-analysis",),
    },
    "modeler": {
        "name": "Modeler",
        "description": "analysis.json -> geometry in the Blender scene (no materials).",
        "system": MODELER_SYSTEM,
        "skills": ("blender-modeling",),
    },
    "texturer": {
        "name": "Texturer",
        "description": "Procedural materials on every part, then final export (.blend, .glb, preview.png).",
        "system": TEXTURER_SYSTEM,
        "skills": ("procedural-materials",),
    },
}


# ----------------------------------------------------------------------
# Wiring
# ----------------------------------------------------------------------

# job.progress emitted when a specialist starts its first task (corrections: CORRECTION_PROGRESS)
DELEGATION_PROGRESS = {"analyser": 10, "modeler": 35, "texturer": 65}
CORRECTION_PROGRESS = 85


def build_swarm(ws: Workspace, bridge: BlenderBridge, client: anthropic.Anthropic | None = None,
                on_event: EventSink | None = None) -> Agent:
    client = client or anthropic.Anthropic(max_retries=4)
    view_image = view_image_tool(ws)
    read_file = read_workspace_file_tool(ws)

    def specialist(key: str, tools: list[Tool]) -> Agent:
        spec = SPECIALISTS[key]
        return Agent(
            name=spec["name"],
            model=config.SPECIALIST_MODEL,
            system=spec["system"],
            tools=tools,
            skills=spec["skills"],
            effort=config.SPECIALIST_EFFORT,
            depth=1,
            client=client,
            on_event=on_event,
        )

    specialists = {
        "analyser": specialist("analyser", [view_image, write_analysis_tool(ws)]),
        "modeler": specialist("modeler", [read_file, view_image, *blender_tools(bridge)]),
        "texturer": specialist("texturer", [read_file, view_image, *blender_tools(bridge, include_export=True)]),
    }

    def delegate(inp: dict) -> ToolOutput:
        key = inp.get("agent")
        task = inp.get("task", "").strip()
        if key not in specialists:
            return ToolOutput.text(f"Unknown agent '{key}'. Choose one of {list(specialists)}.", is_error=True)
        agent = specialists[key]
        attachments = None
        if key == "analyser" and not agent.messages:
            # first analyser task: hand over the photos directly (vision input)
            photos = ws.photos()
            attachments = [image_block(p) for p in photos]
            task += "\n\nAttached photos (also available via view_image): " + ", ".join(
                str(p.relative_to(ws.root)) for p in photos)
        log("Asset Director", 0, f"[delegate →] {agent.name}: {task.splitlines()[0][:140]}")
        # job.progress also carries the specialist's status (agentId / agentStatus), so a front
        # can show which agent is working. The Angular front ignores these extra fields.
        progress = CORRECTION_PROGRESS if agent.messages else DELEGATION_PROGRESS[key]
        if on_event is not None:
            text = f"Correction: {agent.name}" if agent.messages else f"{agent.name} at work"
            on_event(make_event("job.progress", progress=progress, text=text,
                                agentId=key, agentStatus="running"))
        report = agent.run(task, attachments)
        log("Asset Director", 0, f"[reply ←] {agent.name}")
        if on_event is not None:
            on_event(make_event("job.progress", progress=progress, text=f"{agent.name} replied",
                                agentId=key, agentStatus="done"))
        return ToolOutput.text(f"Report from {agent.name}:\n{report}")

    delegate_tool = Tool(
        name="delegate",
        description=(
            "Send a self-contained task to a specialist and wait for its report. "
            + " ".join(f"{k}: {v['description']}" for k, v in SPECIALISTS.items())
            + " A specialist keeps the memory of its previous tasks in this job, so you can send follow-up corrections."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "agent": {"type": "string", "enum": list(specialists)},
                "task": {"type": "string", "description": "Standalone brief: goal, file paths, constraints, expected reply."},
            },
            "required": ["agent", "task"],
        },
        handler=delegate,
    )

    return Agent(
        name="Asset Director",
        model=config.COORDINATOR_MODEL,
        system=COORDINATOR_SYSTEM,
        tools=[delegate_tool, view_image, read_file],
        effort=config.COORDINATOR_EFFORT,
        depth=0,
        client=client,
        on_event=on_event,
    )
