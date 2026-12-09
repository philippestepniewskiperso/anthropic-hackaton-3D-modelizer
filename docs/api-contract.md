# API contract: frontend ↔ agentic backend

Contract between the front (`frontend-angular/`) and the Blender agentic backend (`backend/`).
The front ships with a mock that follows this contract exactly (`useMock: true` in `frontend-angular/src/environments/environment.ts`).
Any change to the contract must be reflected in `frontend-angular/src/app/core/api.models.ts`.

Base URL: `/api` (the Angular dev-server proxies it to `http://localhost:8000`, see `frontend-angular/proxy.conf.json`).

## 1. Create a job

`POST /api/jobs`, `multipart/form-data`

| field    | type                  | required | notes                          |
|----------|-----------------------|----------|--------------------------------|
| `image`  | file jpg / png / webp | yes      | ≤ 10 MB                        |
| `prompt` | string                | no       | user instructions ("low poly", "realistic", …) |

Response `201`:
```json
{ "jobId": "a1b2c3", "status": "queued" }
```

## 2. Job status

`GET /api/jobs/{jobId}`
```json
{
  "jobId": "a1b2c3",
  "status": "queued | running | succeeded | failed",
  "error": "optional message if failed",
  "artifacts": { "glbUrl": "...", "blendUrl": "...", "previewPngUrl": "..." }
}
```
`artifacts` is only present once the job is `succeeded`.

## 3. Event stream (SSE)

`GET /api/jobs/{jobId}/events`, `Content-Type: text/event-stream`

Each SSE message is a `data:` line holding a JSON object:
```
data: {"type":"agent.thread_created","agent":"Blender modeler","ts":"2026-12-09T14:00:00Z"}

```

| `type`                 | fields used                | Managed Agents equivalent              |
|------------------------|----------------------------|----------------------------------------|
| `agent.thread_created` | `agent`                    | `session.thread_created`               |
| `agent.message`        | `agent`, `text`            | `agent.message` / `agent.thread_message_received` |
| `agent.tool_use`       | `agent`, `text` (tool name + summary) | `agent.tool_use`            |
| `job.progress`         | `progress` (0-100), `text?`| — (optional, computed by the backend) |
| `job.completed`        | `artifacts`                | `session.status_idle` + files produced |
| `job.failed`           | `text` (error)             | `session.error`                        |

Common fields: `type` (required), `ts` ISO 8601 (required), `agent` (name of the specialist sub-agent, `"Coordinator"` for the coordinator).

The stream must end after `job.completed` or `job.failed`. The front closes the `EventSource` when it receives one of those two events.

## 4. Artifacts

`GET /api/jobs/{jobId}/artifacts`
```json
{
  "glbUrl": "/api/jobs/a1b2c3/files/model.glb",
  "blendUrl": "/api/jobs/a1b2c3/files/model.blend",
  "previewPngUrl": "/api/jobs/a1b2c3/files/preview.png"
}
```
- `glbUrl` **required**: glTF binary exported from Blender (`bpy.ops.export_scene.gltf(export_format='GLB')`), displayed in the Three.js viewer.
- `blendUrl`, `previewPngUrl` optional (download buttons / thumbnail).
- URLs relative to the same origin (or CORS enabled if absolute).

## CORS / dev

In dev the front goes through the Angular proxy, so no CORS is needed. If the backend is called directly: allow `http://localhost:4200`.

## Extensions (used by the React front `frontend/`)

Additive: the fields and routes above are unchanged, a client that ignores these keeps working.

- `POST /api/jobs` also accepts several photos as a repeated `images` field (up to 20, 15 MB each), and `note` as an alias of `prompt`. `image` and `images` can be combined.
- `GET /api/jobs/{jobId}` also returns:
  `progress` (0-100), `phase` (last progress text), `prompt`, `createdAt`, `finishedAt`,
  `images: [{name, url, sizeBytes}]` and `agents: [{id, name, role, status}]` with `status` in `waiting | running | done | error`.
  `name` is the value of the `agent` field in the events (`Coordinator`, `Analyser`, `Modeler`, `Texturer`).
- `job.progress` events sent when a specialist starts or replies carry `agentId` (`analyser`, `modeler`, `texturer`) and `agentStatus` (`running` / `done`).
- `job.completed` also carries `result`, served too by `GET /api/jobs/{jobId}/result` (`409` until the job has succeeded):
  ```json
  {
    "title": "Chaise en bois", "category": "furniture", "report": "markdown report of the coordinator",
    "durationS": 412, "dimensionsCm": { "x": 45, "y": 85, "z": 50 }, "polygonCount": 1234,
    "materials": ["oak light"],
    "files": [{ "name": "asset.glb", "format": "glb", "url": "/api/jobs/a1b2c3/files/asset.glb", "sizeBytes": 81234 }]
  }
  ```
  `dimensionsCm`: `x` width, `y` height, `z` depth. Every field but `title` and `files` may be missing.
- `GET /api/jobs/{jobId}/images/{index}`: the photos sent with the job, in upload order.
- CORS allows `http://localhost:4200` and `http://localhost:5173` (`SWARM_CORS_ORIGINS`, comma separated).
