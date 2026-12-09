import { EVENT_TYPES, type Api, type ApiError, type Job, type JobEvent, type Result } from './types'

/** Real client for the backend described in docs/api/openapi.yaml. */
export function createHttpApi(baseUrl: string): Api {
  const url = (path: string) => `${baseUrl}${path}`

  async function json<T>(res: Response): Promise<T> {
    if (res.ok) return (await res.json()) as T
    let err: ApiError = { code: 'internal', message: `HTTP ${res.status}` }
    try {
      err = (await res.json()) as ApiError
    } catch {
      /* body was not JSON */
    }
    throw err
  }

  return {
    async createJob(images, note) {
      const form = new FormData()
      images.forEach((f) => form.append('images', f, f.name))
      if (note) form.append('note', note)
      return json<Job>(await fetch(url('/api/jobs'), { method: 'POST', body: form }))
    },
    async getJob(id) {
      return json<Job>(await fetch(url(`/api/jobs/${encodeURIComponent(id)}`)))
    },
    async getResult(id) {
      return json<Result>(await fetch(url(`/api/jobs/${encodeURIComponent(id)}/result`)))
    },
    subscribe(id, onEvent, onConnectionError) {
      const es = new EventSource(url(`/api/jobs/${encodeURIComponent(id)}/events`))
      let finished = false
      for (const type of EVENT_TYPES) {
        es.addEventListener(type, (msg) => {
          const event = JSON.parse((msg as MessageEvent<string>).data) as JobEvent
          if (event.type === 'done' || event.type === 'error') {
            finished = true
            es.close()
          }
          onEvent(event)
        })
      }
      es.onerror = () => {
        if (!finished) onConnectionError?.()
      }
      return () => es.close()
    },
    fileUrl(u) {
      return /^(https?:|blob:|data:)/.test(u) ? u : url(u)
    },
  }
}
