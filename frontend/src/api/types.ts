// Types mirrored from docs/api/openapi.yaml — keep them in sync.

export type JobStatus = 'queued' | 'running' | 'done' | 'error'
export type AgentStatus = 'waiting' | 'running' | 'done' | 'error'

export interface ApiError {
  code:
    | 'invalid_input'
    | 'file_too_large'
    | 'not_found'
    | 'not_ready'
    | 'agent_failed'
    | 'blender_failed'
    | 'internal'
  message: string
}

export interface Agent {
  id: string
  name: string
  role?: string
  status: AgentStatus
  progress: number
}

export interface JobImage {
  name: string
  url: string
  size_bytes?: number
}

export interface Job {
  id: string
  status: JobStatus
  progress: number
  phase?: string
  note?: string | null
  created_at: string
  finished_at?: string | null
  images: JobImage[]
  agents: Agent[]
  error?: ApiError | null
}

export interface LogEntry {
  ts: string
  agent_id: string
  level?: 'info' | 'warning' | 'error'
  message: string
}

export interface ModelFile {
  format: 'glb' | 'blend' | 'stl' | 'obj'
  name: string
  url: string
  size_bytes?: number
}

export interface Result {
  job_id: string
  title: string
  description?: string
  preview_url: string
  dimensions_cm?: { x: number; y: number; z: number }
  polygon_count?: number
  materials?: string[]
  duration_s?: number
  files: ModelFile[]
}

export type JobEvent =
  | { type: 'snapshot'; job: Job }
  | { type: 'agent'; agent: Agent }
  | { type: 'log'; log: LogEntry }
  | { type: 'progress'; progress: number; phase?: string }
  | { type: 'done'; result: Result }
  | { type: 'error'; error: ApiError }

export const EVENT_TYPES: JobEvent['type'][] = ['snapshot', 'agent', 'log', 'progress', 'done', 'error']

export interface Api {
  createJob(images: File[], note?: string): Promise<Job>
  getJob(id: string): Promise<Job>
  getResult(id: string): Promise<Result>
  /** Subscribes to the job's SSE stream. Returns an unsubscribe function. */
  subscribe(id: string, onEvent: (e: JobEvent) => void, onConnectionError?: () => void): () => void
  /** Turns a relative file URL from the API into an absolute one. */
  fileUrl(url: string): string
}
