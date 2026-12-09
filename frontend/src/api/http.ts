import type { Agent, AgentStatus, Api, ApiError, Job, JobStatus, LogEntry, ModelFile, Result } from './types'

/**
 * Real client for the Blender swarm backend (backend/blender-swarm/server.py).
 *
 * The backend speaks docs/api-contract.md (camelCase, `data:`-only SSE, shared with the
 * Angular front) plus a few additive extensions (several photos, agent statuses, /result).
 * This file translates it into the app's own types (src/api/types.ts), so the pages
 * don't depend on the backend's wire format.
 */

// ---------------------------------------------------------------- wire format

type BackendStatus = 'queued' | 'running' | 'succeeded' | 'failed'

interface BackendAgent {
  id: string
  name: string
  role?: string
  status: AgentStatus
}

interface BackendArtifacts {
  glbUrl: string
  blendUrl?: string
  previewPngUrl?: string
}

interface BackendResult {
  title: string
  report?: string
  category?: string
  durationS?: number
  dimensionsCm?: { x: number; y: number; z: number }
  polygonCount?: number
  materials?: string[]
  files?: { name: string; format: string; url: string; sizeBytes?: number }[]
}

interface BackendJob {
  jobId: string
  status: BackendStatus
  error?: string
  artifacts?: BackendArtifacts
  progress?: number
  phase?: string
  prompt?: string
  createdAt?: string
  finishedAt?: string | null
  images?: { name: string; url: string; sizeBytes?: number }[]
  agents?: BackendAgent[]
}

interface BackendEvent {
  type: 'agent.thread_created' | 'agent.message' | 'agent.tool_use' | 'job.progress' | 'job.completed' | 'job.failed'
  ts: string
  agent?: string
  text?: string
  progress?: number
  agentId?: string
  agentStatus?: AgentStatus
  artifacts?: BackendArtifacts
  result?: BackendResult
}

// ---------------------------------------------------------------- translation

/** French labels for the backend's roster. Unknown agents keep the backend's name and role. */
const AGENT_FR: Record<string, { name: string; role: string }> = {
  coordinator: { name: 'Directeur artistique', role: 'Regarde les photos, délègue dans l’ordre et contrôle le rendu final.' },
  analyser: { name: 'Analyste', role: 'Identifie l’objet, mesure ses proportions et le découpe en pièces (analysis.json).' },
  modeler: { name: 'Modeleur', role: 'Construit la géométrie dans Blender à partir de l’analyse.' },
  texturer: { name: 'Textureur', role: 'Applique un matériau procédural à chaque pièce puis exporte les fichiers.' },
}

/** `agent` field of the events → roster id. */
const ID_BY_NAME: Record<string, string> = { Coordinator: 'coordinator', Analyser: 'analyser', Modeler: 'modeler', Texturer: 'texturer' }

const DEFAULT_ROSTER: BackendAgent[] = Object.keys(AGENT_FR).map((id) => ({ id, name: id, status: 'waiting' }))

const STATUS: Record<BackendStatus, JobStatus> = { queued: 'queued', running: 'running', succeeded: 'done', failed: 'error' }

const agentId = (name = '') => ID_BY_NAME[name] ?? name.toLowerCase()
const frName = (id: string) => AGENT_FR[id]?.name ?? id

function toAgent(a: BackendAgent): Agent {
  return {
    id: a.id,
    name: AGENT_FR[a.id]?.name ?? a.name,
    role: AGENT_FR[a.id]?.role ?? a.role,
    status: a.status,
    // the backend only knows "working / not working": a running agent shows a half bar
    progress: a.status === 'done' ? 100 : a.status === 'running' ? 50 : 0,
  }
}

function phaseOf(e: BackendEvent): string | undefined {
  if (e.agentId) {
    if (e.text?.startsWith('Correction')) return `Correction demandée au ${frName(e.agentId)}`
    return e.agentStatus === 'done' ? `${frName(e.agentId)} : terminé` : `En cours : ${frName(e.agentId)}`
  }
  if (e.type === 'job.completed' || e.progress === 100) return 'Modèle terminé'
  if (e.progress === 0) return 'Démarrage…'
  return e.text
}

function toJob(j: BackendJob): Job {
  return {
    id: j.jobId,
    status: STATUS[j.status],
    progress: j.status === 'succeeded' ? 100 : (j.progress ?? 0),
    phase: j.status === 'succeeded' ? 'Modèle terminé' : j.phase ? phaseOf({ type: 'job.progress', ts: '', text: j.phase }) : undefined,
    note: j.prompt || null,
    created_at: j.createdAt ?? new Date().toISOString(),
    finished_at: j.finishedAt ?? null,
    images: (j.images ?? []).map((i) => ({ name: i.name, url: i.url, size_bytes: i.sizeBytes })),
    agents: (j.agents ?? DEFAULT_ROSTER).map(toAgent),
    error: j.error ? { code: 'agent_failed', message: j.error } : null,
  }
}

/** First paragraph of the coordinator's markdown report, as a short description. */
function summary(report?: string): string | undefined {
  const para = report
    ?.split(/\n\s*\n/)
    .map((p) => p.replace(/^#+\s.*$/gm, '').replace(/[*_`>]/g, '').trim())
    .find(Boolean)
  return para && para.length > 280 ? `${para.slice(0, 277)}…` : para
}

function toResult(jobId: string, r: BackendResult | undefined, artifacts: BackendArtifacts | undefined): Result {
  const files: ModelFile[] = (r?.files ?? [])
    .filter((f) => f.format === 'glb' || f.format === 'blend')
    .map((f) => ({ format: f.format as ModelFile['format'], name: f.name, url: f.url, size_bytes: f.sizeBytes }))
  if (!files.length && artifacts) {
    files.push({ format: 'glb', name: 'asset.glb', url: artifacts.glbUrl })
    if (artifacts.blendUrl) files.push({ format: 'blend', name: 'asset.blend', url: artifacts.blendUrl })
  }
  return {
    job_id: jobId,
    title: r?.title ?? 'Modèle 3D',
    description: summary(r?.report),
    preview_url: artifacts?.glbUrl ?? files.find((f) => f.format === 'glb')?.url ?? '',
    dimensions_cm: r?.dimensionsCm,
    polygon_count: r?.polygonCount,
    materials: r?.materials,
    duration_s: r?.durationS,
    files,
  }
}

const ERROR_CODE: Record<number, ApiError['code']> = { 400: 'invalid_input', 415: 'invalid_input', 404: 'not_found', 409: 'not_ready', 413: 'file_too_large' }

// ---------------------------------------------------------------- client

export function createHttpApi(baseUrl: string): Api {
  const url = (path: string) => `${baseUrl}${path}`
  const jobPath = (id: string) => `/api/jobs/${encodeURIComponent(id)}`

  async function json<T>(res: Response): Promise<T> {
    if (res.ok) return (await res.json()) as T
    const err: ApiError = { code: ERROR_CODE[res.status] ?? 'internal', message: `Erreur ${res.status}` }
    try {
      const body = (await res.json()) as { detail?: unknown; error?: unknown }
      const msg = body.detail ?? body.error
      if (typeof msg === 'string') err.message = msg
    } catch {
      /* body was not JSON */
    }
    if (err.code === 'not_ready') err.message = 'Le modèle n’est pas encore prêt.'
    if (err.code === 'not_found') err.message = 'Ce travail est introuvable (le serveur a peut-être redémarré).'
    throw err
  }

  const getBackendJob = async (id: string) => json<BackendJob>(await fetch(url(jobPath(id))))

  return {
    async createJob(images, note) {
      const form = new FormData()
      images.forEach((f) => form.append('images', f, f.name))
      if (note) form.append('prompt', note)
      const created = await json<{ jobId: string }>(await fetch(url('/api/jobs'), { method: 'POST', body: form }))
      return toJob(await getBackendJob(created.jobId))
    },

    async getJob(id) {
      return toJob(await getBackendJob(id))
    },

    async getResult(id) {
      const [r, j] = await Promise.all([json<BackendResult>(await fetch(url(`${jobPath(id)}/result`))), getBackendJob(id)])
      return toResult(id, r, j.artifacts)
    },

    subscribe(id, onEvent, onConnectionError) {
      let closed = false
      let es: EventSource | null = null
      const agents = new Map<string, BackendAgent>()
      let progress = 0

      const setAgent = (aid: string, status: AgentStatus) => {
        const a = agents.get(aid) ?? { id: aid, name: aid, status }
        if (a.status === status && agents.has(aid)) return
        a.status = status
        agents.set(aid, a)
        onEvent({ type: 'agent', agent: toAgent(a) })
      }
      const log = (e: BackendEvent, message: string, level: LogEntry['level'] = 'info') =>
        onEvent({ type: 'log', log: { ts: e.ts, agent_id: agentId(e.agent), level, message } })

      const handle = (e: BackendEvent) => {
        switch (e.type) {
          case 'agent.thread_created':
            setAgent(agentId(e.agent), 'running')
            log(e, 'Démarre.')
            break
          case 'agent.message':
            if (e.text) log(e, e.text)
            break
          case 'agent.tool_use':
            log(e, `🔧 ${e.text ?? ''}`)
            break
          case 'job.progress':
            if (e.agentId && e.agentStatus) setAgent(e.agentId, e.agentStatus)
            progress = Math.max(progress, e.progress ?? 0)
            onEvent({ type: 'progress', progress, phase: phaseOf(e) })
            break
          case 'job.completed':
            agents.forEach((_, aid) => setAgent(aid, 'done'))
            onEvent({ type: 'done', result: toResult(id, e.result, e.artifacts) })
            break
          case 'job.failed':
            agents.forEach((a, aid) => a.status === 'running' && setAgent(aid, 'error'))
            onEvent({ type: 'error', error: { code: 'agent_failed', message: e.text ?? 'Le travail a échoué côté serveur.' } })
            break
        }
      }

      // The backend has no `snapshot` event: send one from GET /api/jobs/{id}, then open the
      // stream. It replays the whole history, so the log is rebuilt after a page reload.
      getBackendJob(id)
        .then((j) => {
          if (closed) return
          // Start from a blank state: the replayed events bring the agents and progress up to date.
          const roster = (j.agents ?? DEFAULT_ROSTER).map((a) => ({ ...a, status: 'waiting' as const }))
          roster.forEach((a) => agents.set(a.id, a))
          const job = toJob({ ...j, agents: roster })
          onEvent({ type: 'snapshot', job: { ...job, status: j.status === 'queued' ? 'queued' : 'running', progress: 0, phase: undefined } })

          es = new EventSource(url(`${jobPath(id)}/events`))
          es.onmessage = (msg: MessageEvent<string>) => {
            let e: BackendEvent
            try {
              e = JSON.parse(msg.data) as BackendEvent
            } catch {
              return
            }
            handle(e)
            if (e.type === 'job.completed' || e.type === 'job.failed') {
              closed = true
              es?.close()
            }
          }
          es.onerror = () => {
            if (!closed) onConnectionError?.()
          }
        })
        .catch((err: ApiError) => !closed && onEvent({ type: 'error', error: err }))

      return () => {
        closed = true
        es?.close()
      }
    },

    fileUrl(u) {
      return /^(https?:|blob:|data:)/.test(u) ? u : url(u)
    },
  }
}
