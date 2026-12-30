export type Color = 'white' | 'black'

export interface PieceVisual {
  kind: 'glyph' | 'letter' | 'image'
  base?: string | null
  text?: string | null
  image?: string | null
  imageBlack?: string | null
  color?: string | null
}

export interface PieceDef {
  id: string
  name: string
  letter: string
  betza: string
  description: string
  builtin: boolean
  fsfName?: string | null
  previewBetza?: string | null
  royal: boolean
  valueMg?: number | null
  valueEg?: number | null
  visual: PieceVisual
  createdAt?: number
  updatedAt?: number
}

export interface VariantRules {
  castling: boolean
  doubleStep: boolean
  enPassant: boolean
  promotionWhite: string[]
  promotionBlack: string[]
  promotionRankWhite?: number | null
  promotionRankBlack?: number | null
  nMoveRule: number
  nFoldRule: number
  stalemate: 'draw' | 'loss' | 'win'
  mustCapture: boolean
}

export interface VariantSpec {
  id?: string | null
  name: string
  description: string
  width: number
  height: number
  fen: string
  pieces: Record<string, string>
  rules: VariantRules
  createdAt?: number
  updatedAt?: number
}

export interface SavedPosition {
  id?: string | null
  name: string
  width: number
  height: number
  fen: string
  pieces: Record<string, string>
}

export interface CompiledVariant {
  key: string
  fen: string
  width: number
  height: number
  pieces: Record<string, PieceDef>
  letters: Record<string, string>
  warnings: string[]
  ini: string
  builtin: boolean
  rules: VariantRules
  name: string
}

export interface EngineSettings {
  skill: number
  elo?: number | null
  movetimeMs: number
  depth?: number | null
  nodes?: number | null
  threads: number
  hashMb: number
}

export interface PlayerConfig {
  kind: 'human' | 'engine'
  engine: EngineSettings
}

export interface Score {
  cp: number | null
  mate: number | null
}

export interface EvalInfo {
  depth: number
  seldepth: number
  nodes: number
  nps: number
  timeMs: number
  score: Score
  pv: string[]
  source: 'player' | 'analysis'
}

export type MoveLabel = 'brilliant' | 'great' | 'book' | 'best' | 'excellent' | 'good' | 'inaccuracy' | 'miss' | 'mistake' | 'blunder' | 'forced'

export interface CoachNote {
  san: string
  text: string
  better: string
  themes: string[]
  phase: string
  bestLine: string[]
  replyLine: string[]
}

export interface MoveClassification {
  label: MoveLabel
  loss: number
  best: string | null
  bestSan?: string
  wpBefore: number
  wpAfter: number
  accuracy?: number
  coach?: CoachNote | null
}

export interface MoveRecord {
  uci: string
  san: string
  fen: string
  color: Color
  captured?: string | null
  eval?: Score | null
  timeMs?: number | null
  classification?: MoveClassification | null
}

export interface GameStatus {
  over: boolean
  result: string
  reason: string
  winner: Color | null
  check: boolean
}

export interface GameState {
  id: string
  variant: CompiledVariant
  startFen: string
  fen: string
  turn: Color
  moves: MoveRecord[]
  redo: number
  legalMoves: string[]
  status: GameStatus
  white: PlayerConfig
  black: PlayerConfig
  paused: boolean
  analysis: boolean
  review: boolean
  reviewPending: number
  accuracy: { white: number | null; black: number | null; moves: number; complete: boolean } | null
  thinking: boolean
  eval: EvalInfo | null
  error: string | null
  version: number
}

export interface MoveComponent {
  atom: [number, number]
  kind: 'leap' | 'ride' | 'hop' | 'grasshop' | 'lame'
  range: number | null
  modality: 'both' | 'move' | 'capture'
  vectors: [number, number][]
}

export interface BetzaAnalysis {
  ok: boolean
  errors: string[]
  position?: number | null
  betza?: string
  origin?: string
  segments?: { text: string; atom: string; atomName: string; kind: string; modalities: string[]; directions: string[]; range: number | null }[]
  components?: MoveComponent[]
  moves?: string[]
  captures?: string[]
  captureReach?: string[]
  valueEstimate?: { mg: number; eg: number }
  canMove?: boolean
  canCapture?: boolean
  hasRangeLimit?: boolean
}

export interface MatchSettings {
  games: number
  swapColors: boolean
  randomOpeningPlies: number
  maxPlies: number
  engine: EngineSettings
  engineB?: EngineSettings | null
  concurrency: number
  adjudicateMate: boolean
  adjudicateResign: boolean
  adjudicateDraw: boolean
  resignCp: number
  resignMoves: number
  drawCp: number
  drawMoves: number
  drawAfterPly: number
  seed?: number | null
}

export interface SideSummary { games: number; wins: number; draws: number; losses: number; score: number }

export interface Summary {
  games: number
  wins: number
  draws: number
  losses: number
  score: number | null
  winPct?: number
  drawPct?: number
  lossPct?: number
  elo: number | null
  eloCensored?: boolean
  eloLow: number | null
  eloHigh: number | null
  scoreStdErr?: number
  los: number | null
  avgPlies: number | null
  asWhite: SideSummary | null
  asBlack: SideSummary | null
  reasons: Record<string, number>
}

export interface ExperimentGame {
  index: number
  aColor: Color
  result: string
  scoreA: number | null
  plies: number
  reason: string
  opening: string[]
  startFen: string
  finalFen?: string
}

export interface ExperimentEntry {
  label: string
  pieceId: string | null
  variantKey: string
  fen: string
  warnings: string[]
  valueEstimate: { mg?: number; eg?: number; override?: boolean; builtin?: boolean } | null
  summary: Summary
  status?: string
  games?: ExperimentGame[]
}

export interface Experiment {
  id: string
  name: string
  type: 'match' | 'comparison'
  status: 'queued' | 'running' | 'done' | 'cancelled' | 'error' | 'interrupted'
  createdAt: number
  startedAt: number | null
  finishedAt: number | null
  error: string | null
  config: any
  progress: { done: number; total: number }
  entries: ExperimentEntry[]
}

// ------------------------------------------------------------------ coach side
export type AnalysisState = 'none' | 'queued' | 'running' | 'done' | 'error'
export type Outcome = 'win' | 'draw' | 'loss' | null
export interface Opening { eco: string; name: string; ply: number }
export interface Progress { done: number; total: number; ahead: number }

export interface GameSummary {
  id: string
  source: 'play' | 'pgn' | 'chesscom' | 'lichess'
  url: string | null
  white: string
  black: string
  whiteElo: number | null
  blackElo: number | null
  result: string
  reason: string
  playedAt: number
  timeControl: string
  userColor: Color | null
  startFen: string
  opening: Opening | null
  analysisState: AnalysisState
  analysisError: string | null
  outcome: Outcome
  progress: Progress | null
  plies: number
  fen: string
  accuracy: { white: number | null; black: number | null } | null
}

export interface ReviewedMove extends MoveClassification { coach: CoachNote; pv: string[] }

export interface FullGame extends Omit<GameSummary, 'plies' | 'fen' | 'accuracy'> {
  moves: { uci: string; san: string; fen: string; clock: number | null }[]
  analysis: {
    scores: Score[]
    wins: number[]
    moves: ReviewedMove[]
    accuracy: { white: number | null; black: number | null }
    phases: Record<Color, Record<string, number>>
    counts: Record<Color, Record<MoveLabel, number>>
  } | null
  trainingPlies: number[]
}

export interface Position { fen: string; legal: string[]; check: boolean; over: boolean; checkmate: boolean; turn: Color; san?: string; uci?: string }
export interface Evaluation { fen: string; score: Score; best: string | null; line: string[]; pv: string[] }
export interface Judgement extends MoveClassification { coach: CoachNote; correct: boolean; score: Score }

export interface GuidedStep { fen: string; uci: string; san: string; note: string; fenAfter: string; legal: string[]; check: boolean; alsoOk?: string[] }

export interface MistakeItem {
  id: string; gameId: string; gameTitle: string; ply: number; fen: string; lastMove: string | null
  played: string; playedSan: string; label: MoveLabel; best: string; bestSan: string; bestLine: string[]
  explanation: string; better: string; themes: string[]; phase: string; box: number; dueAt: number
  legal: string[]; check: boolean
}

export interface Tactic {
  id: string; rating: number; theme: string; themes: string[]; side: Color; lastMove: string; steps: GuidedStep[]; finalFen: string; url: string
}

export interface OpeningLesson {
  id: string; name: string; side: Color; level: string; summary: string; ideas: string[]; length: number; moves: string
  steps?: GuidedStep[]; finalFen?: string
}

export interface Drill { id: string; name: string; level: string; side: Color; goal: 'win' | 'draw'; fen: string; summary: string; tips: string[] }

export interface TrainingStats {
  today: number; streak: number; due: number; total: number; mastered: number; solved: number; attempted: number
  week: { day: string; count: number }[]
}

export interface TrainingHome {
  stats: TrainingStats
  dailyGoal: number
  mistakeThemes: { id: string; name: string; count: number }[]
  tacticThemes: { id: string; name: string }[]
  openings: OpeningLesson[]
  endgames: Drill[]
}

export interface Insights {
  games: number; analysed: number; moves: number; unassigned: number
  accuracy: number | null; recentAccuracy: number | null
  trend: { id: string; at: number; accuracy: number; outcome: Outcome; opponent: string }[]
  phases: Record<string, number>
  labels: Partial<Record<MoveLabel, number>>
  results: Record<Color, { win: number; draw: number; loss: number }>
  openings: { name: string; color: Color; games: number; win: number; draw: number; loss: number; accuracy: number | null }[]
  themes: { id: string; name: string; count: number; share: number; advice: string; practice: string | null; examples: { gameId: string; ply: number; san: string }[] }[]
}

export interface Profile { id: string; name: string; chesscom: string; lichess: string; dailyGoal: number }

/** Tempo's use of the person's ChatGPT account. Tokens never reach the page. */
export interface ChatGPTStatus {
  signedIn: boolean; email: string | null; planAllowed: boolean; pending: boolean; error: string | null
  remembered: string | null; welcomed: boolean; model: string | null; usageUrl: string
}
export interface About {
  kind: 'review' | 'play' | 'mistake' | 'analysis'; id?: string; ply?: number
  baseFen?: string; line?: string[]; revealed?: boolean
}
export interface ChatMessage { role: 'user' | 'assistant'; text: string; about: string; at: number }
export interface Habit { id: string; text: string; about: string; gameId: string | null; ply: number | null; at: number }
export type TutorEvent =
  | { type: 'status'; text: string }
  | { type: 'delta'; text: string }
  | { type: 'done'; habit: Habit | null; empty: boolean }
  | { type: 'error'; code: 'signin' | 'plan' | 'limit' | 'retry' | 'error'; text: string }
export interface AppVersion { version: string; installed: boolean; canQuit: boolean; update: string | null; releases: string }
