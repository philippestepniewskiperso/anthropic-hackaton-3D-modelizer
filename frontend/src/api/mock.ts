import type { Agent, Api, ApiError, Job, JobEvent, LogEntry, Result } from './types'

/**
 * In-browser fake backend that follows the API contract.
 * The job's state is a pure function of the time since it was created,
 * so a page reload during a run picks it up where it was.
 */

export const MOCK_PREVIEW_URL = 'mock:chair'

const TICK_MS = 1200
const TOTAL_TICKS = 18
const STORAGE_KEY = 'modelizer.mockJobs'

const AGENTS: (Omit<Agent, 'status' | 'progress'> & { start: number; end: number })[] = [
  { id: 'coordinator', name: 'Coordinateur', role: 'Répartit le travail entre les spécialistes et valide chaque étape.', start: 0, end: 18 },
  { id: 'image_analyst', name: 'Analyste d’images', role: 'Isole l’objet, extrait les silhouettes et les angles de prise de vue.', start: 1, end: 6 },
  { id: 'geometer', name: 'Géomètre', role: 'Estime les proportions et construit le maillage de base.', start: 5, end: 11 },
  { id: 'blender_scripter', name: 'Scripteur Blender', role: 'Écrit et exécute le script bpy, applique les matériaux, exporte les fichiers.', start: 10, end: 16 },
  { id: 'critic', name: 'Critique', role: 'Compare le rendu aux images d’origine et demande des corrections.', start: 14, end: 18 },
]

const LOGS: [number, string, string][] = [
  [0, 'coordinator', 'Tâche reçue, répartition entre les spécialistes.'],
  [1, 'image_analyst', 'Analyse de la première image : objet isolé, fond retiré.'],
  [3, 'image_analyst', 'Images alignées sur un même repère.'],
  [5, 'image_analyst', 'Silhouettes extraites. Transmis au Géomètre.'],
  [6, 'geometer', 'Proportions estimées : 45 × 50 × 85 cm.'],
  [8, 'geometer', 'Maillage de base : 4 pieds, assise, dossier à barreaux.'],
  [10, 'coordinator', 'Géométrie validée. Passage à Blender.'],
  [11, 'blender_scripter', 'Script bpy généré (212 lignes), exécution en cours…'],
  [13, 'blender_scripter', 'Matériau « chêne clair » appliqué, UV dépliés.'],
  [15, 'critic', 'Écart détecté : dossier 6 % trop haut. Correction demandée.'],
  [16, 'blender_scripter', 'Dossier ajusté. Export model.glb, model.blend, model.stl.'],
  [17, 'critic', 'Rendu conforme aux images d’origine.'],
  [18, 'coordinator', 'Modèle prêt.'],
]

interface Stored {
  id: string
  created_at: string
  note: string | null
  images: { name: string; size_bytes: number }[]
}

const blobUrls = new Map<string, string[]>()

function load(): Record<string, Stored> {
  try {
    return JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? '{}') as Record<string, Stored>
  } catch {
    return {}
  }
}

function find(id: string): Stored {
  const s = load()[id]
  if (!s) throw { code: 'not_found', message: `Job ${id} introuvable.` } satisfies ApiError
  return s
}

function tickOf(s: Stored) {
  return Math.min(TOTAL_TICKS, Math.floor((Date.now() - Date.parse(s.created_at)) / TICK_MS))
}

function agentsAt(t: number): Agent[] {
  return AGENTS.map(({ start, end, ...a }) => {
    const done = t >= end
    const running = !done && t >= start
    return {
      ...a,
      status: done ? 'done' : running ? 'running' : 'waiting',
      progress: done ? 100 : running ? Math.round(((t - start) / (end - start)) * 100) : 0,
    }
  })
}

function phaseAt(t: number, agents: Agent[]) {
  if (t >= TOTAL_TICKS) return 'Modèle terminé'
  const names = agents.filter((a) => a.status === 'running' && a.id !== 'coordinator').map((a) => a.name)
  return names.length ? `En cours : ${names.join(', ')}` : 'Préparation…'
}

function jobAt(s: Stored, t: number): Job {
  const agents = agentsAt(t)
  const done = t >= TOTAL_TICKS
  const urls = blobUrls.get(s.id) ?? []
  return {
    id: s.id,
    status: done ? 'done' : t === 0 ? 'queued' : 'running',
    progress: Math.round((t / TOTAL_TICKS) * 100),
    phase: phaseAt(t, agents),
    note: s.note,
    created_at: s.created_at,
    finished_at: done ? new Date(Date.parse(s.created_at) + TOTAL_TICKS * TICK_MS).toISOString() : null,
    images: s.images.map((img, i) => ({ ...img, url: urls[i] ?? '' })),
    agents,
    error: null,
  }
}

function logAt(s: Stored, entry: [number, string, string]): LogEntry {
  return { ts: new Date(Date.parse(s.created_at) + entry[0] * TICK_MS).toISOString(), agent_id: entry[1], level: 'info', message: entry[2] }
}

function resultOf(s: Stored): Result {
  return {
    job_id: s.id,
    title: 'Chaise en bois',
    description: `Reconstruite à partir de ${s.images.length} image${s.images.length > 1 ? 's' : ''} par ${AGENTS.length} agents (démo, sans backend).`,
    preview_url: MOCK_PREVIEW_URL,
    dimensions_cm: { x: 45, y: 85, z: 50 },
    materials: ['Chêne clair'],
    duration_s: (TOTAL_TICKS * TICK_MS) / 1000,
    files: [
      { format: 'glb', name: 'model.glb', url: '' },
      { format: 'blend', name: 'model.blend', url: '' },
      { format: 'stl', name: 'model.stl', url: '' },
    ],
  }
}

export function createMockApi(): Api {
  return {
    async createJob(images, note) {
      if (images.length === 0) throw { code: 'invalid_input', message: 'Ajoutez au moins une image.' } satisfies ApiError
      const id = `job_${Math.random().toString(36).slice(2, 8)}`
      const stored: Stored = {
        id,
        created_at: new Date().toISOString(),
        note: note || null,
        images: images.map((f) => ({ name: f.name, size_bytes: f.size })),
      }
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...load(), [id]: stored }))
      blobUrls.set(id, images.map((f) => URL.createObjectURL(f)))
      await new Promise((r) => setTimeout(r, 400))
      return jobAt(stored, 0)
    },
    async getJob(id) {
      const s = find(id)
      return jobAt(s, tickOf(s))
    },
    async getResult(id) {
      const s = find(id)
      if (tickOf(s) < TOTAL_TICKS) throw { code: 'not_ready', message: 'Le modèle n’est pas encore prêt.' } satisfies ApiError
      return resultOf(s)
    },
    subscribe(id, onEvent) {
      let s: Stored
      try {
        s = find(id)
      } catch (e) {
        queueMicrotask(() => onEvent({ type: 'error', error: e as ApiError }))
        return () => {}
      }
      let last = tickOf(s)
      const emit = (e: JobEvent) => onEvent(e)
      emit({ type: 'snapshot', job: jobAt(s, last) })
      LOGS.filter((l) => l[0] <= last).forEach((l) => emit({ type: 'log', log: logAt(s, l) }))
      if (last >= TOTAL_TICKS) {
        emit({ type: 'done', result: resultOf(s) })
        return () => {}
      }
      const timer = setInterval(() => {
        const t = tickOf(s)
        if (t === last) return
        const before = agentsAt(last)
        const job = jobAt(s, t)
        job.agents.forEach((a, i) => {
          if (a.status !== before[i].status || a.progress !== before[i].progress) emit({ type: 'agent', agent: a })
        })
        LOGS.filter((l) => l[0] > last && l[0] <= t).forEach((l) => emit({ type: 'log', log: logAt(s, l) }))
        emit({ type: 'progress', progress: job.progress, phase: job.phase })
        last = t
        if (t >= TOTAL_TICKS) {
          clearInterval(timer)
          emit({ type: 'done', result: resultOf(s) })
        }
      }, 250)
      return () => clearInterval(timer)
    },
    fileUrl(u) {
      return u
    },
  }
}
