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
