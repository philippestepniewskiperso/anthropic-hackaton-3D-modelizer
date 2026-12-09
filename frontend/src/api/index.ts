import { createHttpApi } from './http'
import { createMockApi } from './mock'

export * from './types'
export { MOCK_PREVIEW_URL } from './mock'

/**
 * VITE_USE_MOCK=false  → talk to the real backend (VITE_API_URL, default: same origin, proxied to :8000 by Vite).
 * Anything else        → in-browser fake backend, so the UI works before the backend exists.
 */
export const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

export const api = USE_MOCK ? createMockApi() : createHttpApi(import.meta.env.VITE_API_URL ?? '')
