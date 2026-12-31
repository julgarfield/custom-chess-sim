import type {
  About, AppVersion, ChatGPTStatus, ChatMessage, Habit, TutorEvent,
  BetzaAnalysis, Color, CompiledVariant, Evaluation, Experiment, FullGame, GameState, GameSummary, Insights, Judgement,
  MistakeItem, MoveComponent, OpeningLesson, PieceDef, PlayerConfig, Position, Profile, SavedPosition, Tactic,
  TrainingHome, TrainingStats, VariantSpec,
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
    throw new ApiError('Tempo is not running. Open it again to continue.', [], 0)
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
  gameAction: (id: string, action: 'undo' | 'redo' | 'restart' | 'stop' | 'force' | 'resign') => request<GameState>('POST', `/games/${id}/${action}`),
  patchGame: (id: string, body: Partial<{ white: PlayerConfig; black: PlayerConfig; paused: boolean; analysis: boolean; review: boolean }>) =>
    request<GameState>('PATCH', `/games/${id}`, body),
  pgn: (id: string) => request<string>('GET', `/games/${id}/pgn`),

  // ---- coach
  profile: () => request<Profile>('GET', '/profile'),
  saveProfile: (p: Profile) => request<Profile>('PUT', '/profile', p),
  library: () => request<GameSummary[]>('GET', '/library'),
  libraryGame: (id: string) => request<FullGame>('GET', `/library/${id}`),
  libraryPgn: (id: string) => request<string>('GET', `/library/${id}/pgn`),
  importGames: (body: { source: 'pgn' | 'chesscom' | 'lichess'; pgn?: string; username?: string; count?: number; color?: Color | null }) =>
    request<{ added: string[]; duplicates: number; skipped: string[]; first: string }>('POST', '/library/import', body),
  importNewGames: () => request<{ added: string[]; skipped: string[]; errors: string[]; more: boolean }>('POST', '/library/import/new'),
  saveLiveGame: (id: string, opponent: string) => request<{ id: string }>('POST', `/games/${id}/save`, { opponent }),
  analyseGame: (id: string) => request('POST', `/library/${id}/analyse`),
  setSide: (id: string, userColor: Color | null) => request<FullGame>('PATCH', `/library/${id}`, { userColor }),
  deleteGame: (id: string) => request('DELETE', `/library/${id}`),
  position: (fen: string, move?: string) => request<Position>('POST', '/position', { fen, move }),
  evaluate: (fen: string) => request<Evaluation>('POST', '/position/evaluate', { fen }),
  judge: (fen: string, move: string) => request<Judgement>('POST', '/position/judge', { fen, move }),
  training: () => request<TrainingHome>('GET', '/training'),
  mistakes: (q: { theme?: string | null; game?: string | null }) =>
    request<MistakeItem[]>('GET', `/training/mistakes?${new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][])}`),
  mistakeResult: (id: string, success: boolean) => request<MistakeItem>('POST', `/training/mistakes/${id}/result`, { success }),
  tactic: (theme: string, difficulty: string) => request<Tactic>('GET', `/training/tactic?theme=${theme}&difficulty=${difficulty}`),
  openingLesson: (id: string) => request<OpeningLesson>('GET', `/training/openings/${id}`),
  logTraining: (kind: 'tactic' | 'opening' | 'endgame', theme: string, success: boolean) =>
    request<TrainingStats>('POST', '/training/log', { kind, theme, success }),
  insights: () => request<Insights>('GET', '/insights'),

  chatgpt: () => request<ChatGPTStatus>('GET', '/chatgpt'),
  chatgptSignIn: (returnTo: string, otherAccount = false) => request<{ url: string }>('POST', '/chatgpt/signin', { returnTo, otherAccount }),
  chatgptCancel: () => request<ChatGPTStatus>('POST', '/chatgpt/cancel'),
  chatgptSignOut: () => request<ChatGPTStatus & { confirmed: boolean }>('POST', '/chatgpt/signout'),
  chatgptModels: () => request<{ models: { id: string; name: string }[]; selected: string }>('GET', '/chatgpt/models'),
  chatgptUpdate: (c: { model?: string; welcomed?: boolean }) => request<ChatGPTStatus>('PATCH', '/chatgpt', c),
  tutorThread: (a: About) => request<{ id: string; about: string; messages: ChatMessage[] }>('POST', '/tutor/thread', a),
  tutorClear: (a: About) => request('POST', '/tutor/clear', a),
  habits: () => request<Habit[]>('GET', '/tutor/habits'),
  forgetHabit: (id: string) => request<Habit[]>('DELETE', `/tutor/habits/${id}`),

  version: (check = false) => request<AppVersion>('GET', `/version?check=${check}`),
  quit: () => request('POST', '/quit'),
  update: () => request('POST', '/update'),

  experiments: () => request<Experiment[]>('GET', '/experiments'),
  experiment: (id: string, games = false) => request<Experiment>('GET', `/experiments/${id}?games=${games ? 1 : 0}`),
  startExperiment: (cfg: unknown) => request<Experiment>('POST', '/experiments', cfg),
  cancelExperiment: (id: string) => request<Experiment>('POST', `/experiments/${id}/cancel`),
  deleteExperiment: (id: string) => request('DELETE', `/experiments/${id}`),
}

/** Ask the AI coach; the answer arrives piece by piece. */
export async function askTutor(about: About, message: string, onEvent: (e: TutorEvent) => void, signal: AbortSignal): Promise<void> {
  const res = await fetch('/api/tutor/ask', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ about, message }), signal,
  })
  if (!res.ok || !res.body) {
    const d = await res.json().catch(() => null)
    throw new ApiError(typeof d?.detail === 'string' ? d.detail : `HTTP ${res.status}`, [], res.status)
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buf = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) return
    buf += value
    const parts = buf.split('\n\n')
    buf = parts.pop()!
    for (const p of parts) if (p.startsWith('data: ')) onEvent(JSON.parse(p.slice(6)))
  }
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
