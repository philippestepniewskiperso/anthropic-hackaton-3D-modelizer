"""
HTTP API for the Blender Asset Swarm: the backend side of docs/api-contract.md.

    python server.py            # http://127.0.0.1:8000 (the Angular dev proxy targets it)

Each POST /api/jobs queues one swarm run (same pipeline as run_asset_swarm.py).
The agents' events (thread created, messages, tool calls, progress) are pushed to
the front as Server-Sent Events on GET /api/jobs/{id}/events.

Jobs live in memory: they are lost when the server restarts (files stay in outputs/).
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

import config
from agent import make_event
from agents_config import build_swarm
from blender_bridge import BlenderBridge
from run_asset_swarm import build_brief, prepare_photos
from tools.workspace import Workspace

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_CONCURRENT_JOBS = int(os.environ.get("SWARM_MAX_CONCURRENT_JOBS", "1"))
SSE_PING_S = 15
TERMINAL = {"job.completed", "job.failed"}
UPLOADS_DIR = config.OUTPUTS_DIR / "_uploads"

# served file name -> artifact key in the contract
ARTIFACT_FILES = {"asset.glb": "glbUrl", "asset.blend": "blendUrl", "preview.png": "previewPngUrl"}
MEDIA_TYPES = {"asset.glb": "model/gltf-binary", "asset.blend": "application/octet-stream",
               "preview.png": "image/png"}


# ----------------------------------------------------------------------
# Jobs
# ----------------------------------------------------------------------

@dataclass
class Job:
    id: str
    upload: Path
    prompt: str
    status: str = "queued"
    error: str | None = None
    artifacts: dict[str, str] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    # SSE readers: (event loop, asyncio.Event) woken from the worker thread
    _subscribers: set = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def workspace(self) -> Path:
        return config.OUTPUTS_DIR / f"job_{self.id}"

    def push(self, event: dict[str, Any]) -> None:
        """Called from the worker thread for every swarm event."""
        with self._lock:
            self.events.append(event)
            subscribers = list(self._subscribers)
        for loop, wake in subscribers:
            loop.call_soon_threadsafe(wake.set)

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"jobId": self.id, "status": self.status}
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


def run_job(job: Job) -> None:
    """Worker: one full swarm run, translated into contract events."""
    job.status = "running"
    job.push(make_event("job.progress", progress=0, text="Job started"))
    try:
        ws = Workspace(job.workspace)
        prepare_photos([job.upload], ws.photos_dir)
        bridge = BlenderBridge(ws.root)  # no --confirm in API mode
        coordinator = build_swarm(ws, bridge, on_event=job.push)
        report = coordinator.run(build_brief(f"job_{job.id}", ws, job.prompt))
        (ws.root / "report.md").write_text(report + "\n")

        if (ws.root / "asset.glb").exists():
            job.artifacts = collect_artifacts(job)
            job.status = "succeeded"
            job.push(make_event("job.progress", progress=100, text="Export done"))
            job.push(make_event("job.completed", agent="Coordinator", artifacts=job.artifacts))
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
    allow_origins=["http://localhost:4200"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_job(job_id: str) -> Job:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, f"Unknown job '{job_id}'")
    return job


@app.post("/api/jobs", status_code=201)
async def create_job(image: UploadFile = File(...), prompt: str = Form("")) -> dict[str, str]:
    ext = ALLOWED_TYPES.get((image.content_type or "").lower())
    if ext is None:
        raise HTTPException(415, "image must be jpg, png or webp")
    data = await image.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "image must be 10 MB or less")
    if not data:
        raise HTTPException(400, "image is empty")

    job_id = uuid.uuid4().hex[:12]
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    upload = UPLOADS_DIR / f"{job_id}{ext}"
    upload.write_bytes(data)

    job = Job(id=job_id, upload=upload, prompt=prompt.strip())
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
