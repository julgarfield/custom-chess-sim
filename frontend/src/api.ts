import type {
  BetzaAnalysis, CompiledVariant, Experiment, GameState, MoveComponent, PieceDef, PlayerConfig,
  SavedPosition, VariantSpec,
} from './types'

export class ApiError extends Error {
  errors: string[]
  status: number
  constructor(message: string, errors: string[], status: number) {
    super(message)
    this.errors = errors
    this.status = status
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError('Cannot reach the backend. Is the server running on port 8000?', [], 0)
  }
  const text = await res.text()
  let data: any = null
  try { data = text ? JSON.parse(text) : null } catch { data = text }
  if (!res.ok) {
    const detail = data?.detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      throw new ApiError(detail.message ?? 'Request failed', detail.errors ?? [], res.status)
    }
    if (Array.isArray(detail)) {
      // FastAPI validation errors
      const errs = detail.map((d: any) => `${(d.loc ?? []).slice(1).join('.')}: ${d.msg}`)
      throw new ApiError('Invalid input', errs, res.status)
    }
    throw new ApiError(typeof detail === 'string' ? detail : `HTTP ${res.status}`, [], res.status)
  }
  return data as T
}

export const api = {
  health: () => request<any>('GET', '/health'),

  pieces: () => request<PieceDef[]>('GET', '/pieces'),
  createPiece: (p: Partial<PieceDef>) => request<PieceDef>('POST', '/pieces', p),
  updatePiece: (id: string, p: Partial<PieceDef>) => request<PieceDef>('PUT', `/pieces/${id}`, p),
  deletePiece: (id: string) => request<{ ok: boolean; usedBy: string[] }>('DELETE', `/pieces/${id}`),

  analyze: (body: { betza: string; width?: number; height?: number; origin?: string; occupied?: Record<string, 'own' | 'enemy'>; color?: 'white' | 'black' }) =>
    request<BetzaAnalysis>('POST', '/betza/analyze', body),
  compose: (components: MoveComponent[]) => request<{ ok: boolean; betza?: string; errors?: string[] }>('POST', '/betza/compose', { components }),

  variants: () => request<VariantSpec[]>('GET', '/variants'),
  saveVariant: (v: VariantSpec) => request<VariantSpec>('POST', '/variants', v),
  deleteVariant: (id: string) => request('DELETE', `/variants/${id}`),
  compileVariant: (v: VariantSpec) => request<CompiledVariant>('POST', '/variants/compile', v),

  positions: () => request<SavedPosition[]>('GET', '/positions'),
  savePosition: (p: SavedPosition) => request<SavedPosition>('POST', '/positions', p),
  deletePosition: (id: string) => request('DELETE', `/positions/${id}`),

  newGame: (body: { variant?: VariantSpec; variantId?: string; fen?: string; white: PlayerConfig; black: PlayerConfig; analysis: boolean; review?: boolean }) =>
    request<GameState>('POST', '/games', body),
  game: (id: string) => request<GameState>('GET', `/games/${id}`),
  move: (id: string, uci: string) => request<GameState>('POST', `/games/${id}/move`, { uci }),
  gameAction: (id: string, action: 'undo' | 'redo' | 'restart' | 'stop' | 'force') => request<GameState>('POST', `/games/${id}/${action}`),
  patchGame: (id: string, body: Partial<{ white: PlayerConfig; black: PlayerConfig; paused: boolean; analysis: boolean; review: boolean }>) =>
    request<GameState>('PATCH', `/games/${id}`, body),
  pgn: (id: string) => request<string>('GET', `/games/${id}/pgn`),

  experiments: () => request<Experiment[]>('GET', '/experiments'),
  experiment: (id: string, games = false) => request<Experiment>('GET', `/experiments/${id}?games=${games ? 1 : 0}`),
  startExperiment: (cfg: unknown) => request<Experiment>('POST', '/experiments', cfg),
  cancelExperiment: (id: string) => request<Experiment>('POST', `/experiments/${id}/cancel`),
  deleteExperiment: (id: string) => request('DELETE', `/experiments/${id}`),
}

export function gameSocketUrl(id: string): string {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/api/games/${id}/ws`
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.errors.length ? `${e.message}: ${e.errors.join(' • ')}` : e.message
  if (e instanceof Error) return e.message
  return String(e)
}
