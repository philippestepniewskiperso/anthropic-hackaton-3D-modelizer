# API contract — 3D Modelizer

> **The real backend (`backend/blender-swarm/server.py`) implements [`../api-contract.md`](../api-contract.md) and its extensions, not this contract.**
> The React front talks to it through `frontend/src/api/http.ts`, which translates its format into the types below.
> This contract is still what the front's pages and its in-browser mock (`frontend/src/api/mock.ts`) use.

Source of truth: [`openapi.yaml`](openapi.yaml). This page is the short version.
Both humans and coding agents should read it before touching `backend/` or `frontend/`.

## Rules

1. `openapi.yaml` wins. If code and contract disagree, fix the code, or change the
   contract first in its own commit.
2. JSON fields use `snake_case`. Timestamps are ISO 8601 UTC (`2026-12-09T14:02:00Z`).
3. IDs are opaque strings (`job_…`). Never parse them.
4. Every error returns `{ "code": "...", "message": "..." }` with a code from `Error.code`.
5. The backend never blocks on `POST /api/jobs`: it returns `202` right away and runs the agents in the background.
6. Every event in the SSE stream is also reflected in `GET /api/jobs/{id}`. A client that reconnects calls it and gets the full state.
7. File URLs in responses are relative to the API base URL.

## Flow (one per page)

| Page | Call | Result |
|---|---|---|
| 1 · Import | `POST /api/jobs` (multipart: `images` repeated, optional `note`) | `202` + `Job` → go to page 2 with `job.id` |
| 2 · Agents | `GET /api/jobs/{id}/events` (SSE) | `snapshot`, then `agent` / `log` / `progress`, then `done` or `error` |
| 3 · Résultat | `GET /api/jobs/{id}/result` | `Result`; the viewer loads `preview_url` (`.glb`) |

Downloads: `GET /api/jobs/{id}/files/{fileName}`.

## Statuses

- Job: `queued` → `running` → `done` | `error`
- Agent: `waiting` → `running` → `done` | `error`
- `progress` is an integer from 0 to 100. Job `progress` only goes up.

## SSE format

```
event: agent
data: {"type":"agent","agent":{"id":"geometer","name":"Géomètre","status":"running","progress":40}}

event: log
data: {"type":"log","log":{"ts":"2026-12-09T14:02:36Z","agent_id":"geometer","message":"Proportions estimées : 45 × 50 × 85 cm."}}

event: done
data: {"type":"done","result":{"job_id":"job_7f3a2c","title":"Chaise en bois","preview_url":"/api/jobs/job_7f3a2c/files/model.glb","files":[...]}}
```

Send a comment line (`: ping`) every 15 s to keep the connection open.

## Agent IDs (suggested, can be changed)

| `id` | Role |
|---|---|
| `coordinator` | Splits the work and validates each step |
| `image_analyst` | Isolates the object, extracts silhouettes and camera angles |
| `geometer` | Estimates proportions and builds the base mesh |
| `blender_scripter` | Writes and runs the `bpy` script, applies materials, exports files |
| `critic` | Compares the render with the source images and asks for fixes |

The frontend must not hard-code this list: it shows whatever `job.agents` contains.

## Example

```bash
curl -F images=@face.jpg -F images=@profil.jpg -F note="chaise en bois" \
     http://localhost:8000/api/jobs
curl -N http://localhost:8000/api/jobs/job_7f3a2c/events
curl http://localhost:8000/api/jobs/job_7f3a2c/result
```
