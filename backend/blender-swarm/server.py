"""
HTTP API for the Blender Asset Swarm: the backend side of docs/api-contract.md.

    python server.py            # http://127.0.0.1:8000 (the Angular dev proxy targets it)

Each POST /api/jobs queues one swarm run (same pipeline as run_asset_swarm.py).
The agents' events (thread created, messages, tool calls, progress) are pushed to
the front as Server-Sent Events on GET /api/jobs/{id}/events.

Jobs live in memory: they are lost when the server restarts (files stay in outputs/).

Extensions to docs/api-contract.md (all additive, the Angular front ignores them):
- POST accepts several photos (`images`, repeated) and `note` as an alias of `prompt`;
- GET /api/jobs/{id} also returns the roster with each agent's status, the progress,
  the uploaded photos and timestamps;
- job.progress events carry `agentId` / `agentStatus` when a specialist starts or replies;
- job.completed carries `result` (title, dimensions, polygons, materials, report), also
  served by GET /api/jobs/{id}/result.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

import config
from agent import make_event
from agents_config import SPECIALISTS, build_swarm
from blender_bridge import BlenderBridge
from run_asset_swarm import build_brief, prepare_photos
from tools.workspace import Workspace

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_UPLOAD_FILES = 20
ALLOWED_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_CONCURRENT_JOBS = int(os.environ.get("SWARM_MAX_CONCURRENT_JOBS", "1"))
SSE_PING_S = 15
TERMINAL = {"job.completed", "job.failed"}
UPLOADS_DIR = config.OUTPUTS_DIR / "_uploads"
CORS_ORIGINS = os.environ.get("SWARM_CORS_ORIGINS", "http://localhost:4200,http://localhost:5173").split(",")

# Roster as shown to the front: `name` is the `agent` field of the SSE events.
ROSTER = [{"id": "coordinator", "name": "Coordinator",
           "role": "Looks at the photos, delegates in order, checks the final render."}] + [
    {"id": key, "name": spec["name"], "role": spec["description"]} for key, spec in SPECIALISTS.items()]
AGENT_ID_BY_NAME = {a["name"]: a["id"] for a in ROSTER}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

# served file name -> artifact key in the contract
ARTIFACT_FILES = {"asset.glb": "glbUrl", "asset.blend": "blendUrl", "preview.png": "previewPngUrl"}
MEDIA_TYPES = {"asset.glb": "model/gltf-binary", "asset.blend": "application/octet-stream",
               "preview.png": "image/png"}


# ----------------------------------------------------------------------
# Jobs
# ----------------------------------------------------------------------

@dataclass
class Upload:
    path: Path
    name: str  # original file name
    size: int


@dataclass
class Job:
    id: str
    uploads: list[Upload]
    prompt: str
    status: str = "queued"
    error: str | None = None
    artifacts: dict[str, str] | None = None
    result: dict[str, Any] | None = None
    progress: int = 0
    phase: str = ""
    created_at: str = field(default_factory=now_iso)
    finished_at: str | None = None
    agents: dict[str, dict[str, Any]] = field(
        default_factory=lambda: {a["id"]: {**a, "status": "waiting"} for a in ROSTER})
    events: list[dict[str, Any]] = field(default_factory=list)
    # SSE readers: (event loop, asyncio.Event) woken from the worker thread
    _subscribers: set = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def workspace(self) -> Path:
        return config.OUTPUTS_DIR / f"job_{self.id}"

    def set_agent(self, agent_id: str | None, status: str) -> None:
        if agent_id in self.agents:
            self.agents[agent_id]["status"] = status

    def _track(self, event: dict[str, Any]) -> None:
        """Keep the snapshot returned by GET /api/jobs/{id} in step with the events."""
        t = event["type"]
        if t == "agent.thread_created":
            self.set_agent(AGENT_ID_BY_NAME.get(event.get("agent", "")), "running")
        elif t == "job.progress":
            self.progress = max(self.progress, int(event.get("progress", 0)))
            self.phase = event.get("text") or self.phase
            if event.get("agentId"):
                self.set_agent(event["agentId"], event.get("agentStatus", "running"))
        elif t == "job.completed":
            self.progress = 100
            for a in self.agents.values():
                a["status"] = "done"
        elif t == "job.failed":
            for a in self.agents.values():
                if a["status"] == "running":
                    a["status"] = "error"
        if t in TERMINAL:
            self.finished_at = event["ts"]

    def push(self, event: dict[str, Any]) -> None:
        """Called from the worker thread for every swarm event."""
        with self._lock:
            self._track(event)
            self.events.append(event)
            subscribers = list(self._subscribers)
        for loop, wake in subscribers:
            loop.call_soon_threadsafe(wake.set)

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "jobId": self.id,
            "status": self.status,
            # extensions
            "progress": self.progress,
            "phase": self.phase,
            "prompt": self.prompt,
            "createdAt": self.created_at,
            "finishedAt": self.finished_at,
            "images": [{"name": u.name, "url": f"/api/jobs/{self.id}/images/{i}", "sizeBytes": u.size}
                       for i, u in enumerate(self.uploads)],
            "agents": list(self.agents.values()),
        }
        if self.error:
            out["error"] = self.error
        if self.status == "succeeded" and self.artifacts:
            out["artifacts"] = self.artifacts
        return out


JOBS: dict[str, Job] = {}
EXECUTOR = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_JOBS, thread_name_prefix="swarm-job")


def collect_artifacts(job: Job) -> dict[str, str]:
    return {key: f"/api/jobs/{job.id}/files/{name}"
            for name, key in ARTIFACT_FILES.items() if (job.workspace / name).exists()}


def build_result(job: Job, bridge: BlenderBridge, report: str, duration_s: float) -> dict[str, Any]:
    """Metadata for the result page, from analysis.json and the final Blender scene.
    Best effort: a missing piece is left out, it never fails the job."""
    ws = job.workspace
    result: dict[str, Any] = {"title": "3D asset", "report": report, "durationS": round(duration_s)}
    try:
        analysis = json.loads((ws / "analysis.json").read_text())
        result["title"] = str(analysis.get("object") or result["title"])
        if analysis.get("category"):
            result["category"] = analysis["category"]
    except (OSError, ValueError):
        pass
    info = bridge.scene_info()
    scene = info.data.get("scene") if info.ok else None
    if scene:
        size = (scene.get("overall_bbox") or {}).get("size_whd_m")
        if size and len(size) == 3:
            # width (X), height (Z), depth (Y), in cm
            result["dimensionsCm"] = {"x": round(size[0] * 100, 1), "y": round(size[2] * 100, 1),
                                      "z": round(size[1] * 100, 1)}
        result["polygonCount"] = scene.get("total_polygons")
        materials = sorted({m for o in scene.get("objects", []) for m in o.get("materials", [])})
        result["materials"] = [m.removeprefix("MAT_").replace("_", " ") for m in materials]
    result["files"] = [{"name": name, "format": name.rsplit(".", 1)[1], "url": url,
                        "sizeBytes": (ws / name).stat().st_size}
                       for name, url in ((n, f"/api/jobs/{job.id}/files/{n}") for n in ARTIFACT_FILES)
                       if (ws / name).exists()]
    return result


def run_job(job: Job) -> None:
    """Worker: one full swarm run, translated into contract events."""
    job.status = "running"
    job.push(make_event("job.progress", progress=0, text="Job started",
                        agentId="coordinator", agentStatus="running"))
    t0 = time.time()
    try:
        ws = Workspace(job.workspace)
        prepare_photos([u.path for u in job.uploads], ws.photos_dir)
        bridge = BlenderBridge(ws.root)  # no --confirm in API mode
        coordinator = build_swarm(ws, bridge, on_event=job.push)
        report = coordinator.run(build_brief(f"job_{job.id}", ws, job.prompt))
        (ws.root / "report.md").write_text(report + "\n")

        if (ws.root / "asset.glb").exists():
            job.artifacts = collect_artifacts(job)
            job.result = build_result(job, bridge, report, time.time() - t0)
            job.status = "succeeded"
            job.push(make_event("job.progress", progress=100, text="Export done"))
            job.push(make_event("job.completed", agent="Coordinator", artifacts=job.artifacts,
                                result=job.result))
        else:
            job.error = "The swarm finished without producing asset.glb. " + report[-500:]
            job.status = "failed"
            job.push(make_event("job.failed", agent="Coordinator", text=job.error))
    except BaseException as e:  # SystemExit from find_blender, API errors, ...
        traceback.print_exc()
        job.error = f"{type(e).__name__}: {e}"
        job.status = "failed"
        job.push(make_event("job.failed", agent="Coordinator", text=job.error))


# ----------------------------------------------------------------------
# API
# ----------------------------------------------------------------------

app = FastAPI(title="Blender Asset Swarm API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_job(job_id: str) -> Job:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, f"Unknown job '{job_id}'")
    return job


@app.post("/api/jobs", status_code=201)
async def create_job(
    image: UploadFile | None = File(None),
    images: list[UploadFile] | None = File(None),  # extension: several photos of the object
    prompt: str = Form(""),
    note: str = Form(""),  # extension: alias of prompt
) -> dict[str, str]:
    files = ([image] if image else []) + list(images or [])
    if not files:
        raise HTTPException(400, "send at least one photo in 'image' or 'images'")
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(400, f"{MAX_UPLOAD_FILES} photos at most")

    job_id = uuid.uuid4().hex[:12]
    received: list[tuple[UploadFile, bytes, str]] = []
    for f in files:
        ext = ALLOWED_TYPES.get((f.content_type or "").lower())
        if ext is None:
            raise HTTPException(415, f"{f.filename}: must be jpg, png or webp")
        data = await f.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"{f.filename}: 15 MB at most")
        if not data:
            raise HTTPException(400, f"{f.filename}: empty file")
        received.append((f, data, ext))

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    uploads = []
    for i, (f, data, ext) in enumerate(received):
        path = UPLOADS_DIR / f"{job_id}_{i:02d}{ext}"
        path.write_bytes(data)
        uploads.append(Upload(path=path, name=f.filename or path.name, size=len(data)))

    job = Job(id=job_id, uploads=uploads, prompt=(prompt or note).strip())
    JOBS[job_id] = job
    response = {"jobId": job_id, "status": job.status}  # "queued", before a worker can pick it up
    EXECUTOR.submit(run_job, job)
    return response


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    return get_job(job_id).to_json()


@app.get("/api/jobs/{job_id}/artifacts")
def job_artifacts(job_id: str):
    job = get_job(job_id)
    if job.status != "succeeded" or not job.artifacts:
        return JSONResponse({"error": f"job is {job.status}, no artifacts yet"}, status_code=409)
    return job.artifacts


@app.get("/api/jobs/{job_id}/result")
def job_result(job_id: str):
    """Extension: metadata for a result page (title, dimensions, polygons, materials, report)."""
    job = get_job(job_id)
    if job.status != "succeeded" or not job.result:
        return JSONResponse({"error": f"job is {job.status}, no result yet"}, status_code=409)
    return job.result


@app.get("/api/jobs/{job_id}/images/{index}")
def job_image(job_id: str, index: int):
    """Extension: the photos sent with the job, in upload order."""
    job = get_job(job_id)
    if not 0 <= index < len(job.uploads):
        raise HTTPException(404, f"No image {index} for job {job_id}")
    return FileResponse(job.uploads[index].path)


@app.get("/api/jobs/{job_id}/files/{name}")
def job_file(job_id: str, name: str):
    job = get_job(job_id)
    path = job.workspace / name
    if name not in ARTIFACT_FILES or not path.exists():
        raise HTTPException(404, f"No file '{name}' for job {job_id}")
    return FileResponse(path, media_type=MEDIA_TYPES[name], filename=name)


@app.get("/api/jobs/{job_id}/events")
async def job_events(job_id: str, request: Request):
    job = get_job(job_id)
    # EventSource sends Last-Event-ID when it reconnects: resume instead of replaying everything
    try:
        start = int(request.headers.get("last-event-id", "-1")) + 1
    except ValueError:
        start = 0

    async def stream():
        loop = asyncio.get_running_loop()
        wake = asyncio.Event()
        sub = (loop, wake)
        with job._lock:
            job._subscribers.add(sub)
        idx = start
        try:
            while True:
                wake.clear()  # clear before reading so a push in between is not missed
                with job._lock:
                    pending = job.events[idx:]
                for ev in pending:
                    yield f"id: {idx}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    idx += 1
                    if ev["type"] in TERMINAL:
                        return
                if await request.is_disconnected():
                    return
                try:
                    await asyncio.wait_for(wake.wait(), timeout=SSE_PING_S)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            with job._lock:
                job._subscribers.discard(sub)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    import uvicorn

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY (environment or .env) before starting the server.")
    print(f"Blender: {config.find_blender()}")
    print(f"Models:  coordinator={config.COORDINATOR_MODEL}  specialists={config.SPECIALIST_MODEL}")
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
