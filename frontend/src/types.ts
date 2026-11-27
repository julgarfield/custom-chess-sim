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

export interface MoveClassification {
  label: 'brilliant' | 'great' | 'best' | 'excellent' | 'good' | 'inaccuracy' | 'mistake' | 'blunder' | 'forced'
  loss: number
  best: string | null
  bestSan?: string
  wpBefore: number
  wpAfter: number
  accuracy?: number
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
