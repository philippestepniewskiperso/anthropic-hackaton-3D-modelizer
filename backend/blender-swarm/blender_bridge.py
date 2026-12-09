"""
Host-side bridge to a local Blender install.

Every call spawns `blender --background [scene.blend] --python blender_runner.py -- <action>`.
The scene lives in outputs/<asset>/scene.blend, so state persists between calls
and between agents (Modeler, then Texturer) without a long-running Blender.

Self-test (no LLM involved):
    python blender_bridge.py --selftest
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import config

RUNNER = config.ROOT / "blender_runner.py"
_RESULT_RE = re.compile(r"<<<SWARM_RESULT>>>\s*(.*?)\s*<<<END_SWARM_RESULT>>>", re.S)
# Blender 4.x/5.x log lines: "00:00.352  blend | ...", "14:57:01 | INFO: ...", "INFO Draco ..."
_LOG_LINE_RE = re.compile(r"^(\d{2}:\d{2}[.:]\d+\s|INFO\s)")


def _truncate(text: str, limit: int = config.TOOL_OUTPUT_MAX_CHARS) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n... [{len(text) - limit} chars truncated] ...\n{text[-half:]}"


def _clean_stdout(stdout: str) -> str:
    """Drop Blender's banner/noise, keep what the user script printed."""
    stdout = _RESULT_RE.sub("", stdout)
    noise = ("Blender ", "Read prefs", "Read blend", "Info: Saved", "Saved \"", "Blender quit",
             "Fra:", "Time:", "found bundled python")
    lines = [
        l for l in stdout.splitlines()
        if l.strip() and not l.startswith(noise) and not _LOG_LINE_RE.match(l)
    ]
    return "\n".join(lines)


@dataclass
class BlenderResult:
    ok: bool
    data: dict = field(default_factory=dict)
    stdout: str = ""
    stderr: str = ""

    def error_text(self) -> str:
        return self.data.get("error") or _truncate(self.stderr) or "Blender failed without a message."


class BlenderBridge:
    """One bridge per asset workspace. Calls are serialized with a lock."""

    def __init__(self, workspace: Path, confirm: Callable[[str, str], bool] | None = None):
        self.workspace = workspace.resolve()
        self.scene = self.workspace / "scene.blend"
        self.scripts_dir = self.workspace / "scripts"
        self.renders_dir = self.workspace / "renders"
        self.blender = config.find_blender()
        self.confirm = confirm
        self._lock = threading.Lock()
        self._script_counter = 0
        self._render_counter = 0
        for d in (self.workspace, self.scripts_dir, self.renders_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._script_counter = len(list(self.scripts_dir.glob("*.py")))
        self._render_counter = len(list(self.renders_dir.glob("*.png")))

    # ------------------------------------------------------------------
    def _run(self, action: str, *extra: str) -> BlenderResult:
        cmd = [self.blender, "--background", "--factory-startup"]
        is_new = not self.scene.exists()
        if not is_new:
            cmd.append(str(self.scene))
        cmd += ["--python-exit-code", "1", "--python", str(RUNNER), "--",
                action, "--scene", str(self.scene)]
        if is_new:
            cmd.append("--new")
        cmd += list(extra)
        with self._lock:
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=self.workspace,
                    capture_output=True,
                    text=True,
                    timeout=config.BLENDER_TIMEOUT_S,
                )
            except subprocess.TimeoutExpired:
                return BlenderResult(False, {"error": f"Blender timed out after {config.BLENDER_TIMEOUT_S}s."})
        match = _RESULT_RE.search(proc.stdout)
        data = json.loads(match.group(1)) if match else {}
        ok = bool(data.get("ok")) and proc.returncode == 0
        return BlenderResult(ok, data, _clean_stdout(proc.stdout), proc.stderr)

    # ------------------------------------------------------------------
    def execute(self, code: str, description: str) -> BlenderResult:
        self._script_counter += 1
        slug = re.sub(r"[^a-z0-9]+", "_", description.lower()).strip("_")[:40] or "script"
        script_path = self.scripts_dir / f"{self._script_counter:03d}_{slug}.py"
        script_path.write_text(f"# {description}\n{code}\n")
        if self.confirm and not self.confirm(description, code):
            return BlenderResult(False, {"error": "The user refused to run this script. Ask the coordinator how to proceed."})
        return self._run("exec", "--user-script", str(script_path))

    def scene_info(self) -> BlenderResult:
        return self._run("info")

    def render_preview(self, view: str = "three_quarter", engine: str = "workbench",
                       resolution: int = 512) -> BlenderResult:
        self._render_counter += 1
        out = self.renders_dir / f"{self._render_counter:03d}_{view}_{engine}.png"
        return self._run("render", "--out", str(out), "--view", view,
                         "--engine", engine, "--resolution", str(resolution))

    def export(self, resolution: int = 1024) -> BlenderResult:
        return self._run("export", "--out-dir", str(self.workspace), "--resolution", str(resolution))


# ----------------------------------------------------------------------
# Self-test
# ----------------------------------------------------------------------

SELFTEST_SCRIPT = """
import bpy
root = bpy.data.objects.new("ROOT", None)
bpy.context.scene.collection.objects.link(root)
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
cube = bpy.context.active_object
cube.name = "part_body"
cube.parent = root
mat = bpy.data.materials.new("MAT_body")
mat.use_nodes = True
bsdf = mat.node_tree.nodes["Principled BSDF"]
bsdf.inputs["Base Color"].default_value = (0.8, 0.3, 0.1, 1)
bsdf.inputs["Roughness"].default_value = 0.4
cube.data.materials.append(mat)
print("selftest cube created")
"""


def selftest() -> None:
    ws = config.OUTPUTS_DIR / "selftest"
    if ws.exists():
        import shutil
        shutil.rmtree(ws)
    bridge = BlenderBridge(ws)
    print(f"Blender: {bridge.blender}")

    steps = [
        ("execute", lambda: bridge.execute(SELFTEST_SCRIPT, "selftest cube")),
        ("scene_info", bridge.scene_info),
        ("render workbench", lambda: bridge.render_preview("front", "workbench")),
        ("export", bridge.export),
    ]
    failed = False
    for name, fn in steps:
        res = fn()
        status = "OK " if res.ok else "FAIL"
        print(f"[{status}] {name}")
        if res.stdout:
            print("       stdout:", res.stdout.replace("\n", "\n               "))
        if not res.ok:
            failed = True
            print("       error:", res.error_text())
        elif name == "scene_info":
            print("       bbox:", res.data["scene"]["overall_bbox"])
        elif name.startswith("render"):
            print("       png:", res.data["path"])
        elif name == "export":
            print("       files:", *res.data["files"], sep="\n         ")
            print("       preview engine:", res.data["render_engine"])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        print(__doc__)
