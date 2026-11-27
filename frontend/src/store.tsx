import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, errorText } from './api'
import type { PieceDef, VariantSpec } from './types'

export const STANDARD_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
export const STANDARD_MAP: Record<string, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' }

export function defaultSpec(): VariantSpec {
  return {
    id: null,
    name: 'Standard chess',
    description: '',
    width: 8,
    height: 8,
    fen: STANDARD_FEN,
    pieces: { ...STANDARD_MAP },
    rules: {
      castling: true, doubleStep: true, enPassant: true,
      promotionWhite: ['queen', 'rook', 'bishop', 'knight'], promotionBlack: ['queen', 'rook', 'bishop', 'knight'],
      promotionRankWhite: null, promotionRankBlack: null, nMoveRule: 50, nFoldRule: 3, stalemate: 'draw', mustCapture: false,
    },
  }
}

interface Toast { id: number; text: string; kind: 'info' | 'error' | 'ok' }

interface Ctx {
  pieces: PieceDef[]
  piecesById: Record<string, PieceDef>
  reloadPieces: () => Promise<void>
  setup: VariantSpec
  setSetup: (s: VariantSpec) => void
  toast: (text: string, kind?: Toast['kind']) => void
  toastError: (e: unknown) => void
  health: any
}

const AppCtx = createContext<Ctx | null>(null)

function loadSetup(): VariantSpec {
  try {
    const raw = localStorage.getItem('chesslab.setup')
    if (raw) return { ...defaultSpec(), ...JSON.parse(raw) }
  } catch { /* storage unavailable */ }
  return defaultSpec()
}

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [pieces, setPieces] = useState<PieceDef[]>([])
  const [setup, setSetupState] = useState<VariantSpec>(loadSetup)
  const [toasts, setToasts] = useState<Toast[]>([])
  const [health, setHealth] = useState<any>(null)

  const toast = useCallback((text: string, kind: Toast['kind'] = 'info') => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t, { id, text, kind }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === 'error' ? 7000 : 3500)
  }, [])
  const toastError = useCallback((e: unknown) => toast(errorText(e), 'error'), [toast])

  const reloadPieces = useCallback(async () => {
    try { setPieces(await api.pieces()) } catch (e) { toastError(e) }
  }, [toastError])

  useEffect(() => {
    reloadPieces()
    api.health().then(setHealth).catch(() => setHealth({ engine: { ok: false, error: 'backend unreachable' } }))
  }, [reloadPieces])

  const setSetup = useCallback((s: VariantSpec) => {
    setSetupState(s)
    try { localStorage.setItem('chesslab.setup', JSON.stringify(s)) } catch { /* ignore */ }
  }, [])

  const piecesById = useMemo(() => Object.fromEntries(pieces.map((p) => [p.id, p])), [pieces])

  return (
    <AppCtx.Provider value={{ pieces, piecesById, reloadPieces, setup, setSetup, toast, toastError, health }}>
      {children}
      <div className="toast-wrap">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>)}
      </div>
    </AppCtx.Provider>
  )
}

export function useApp(): Ctx {
  const c = useContext(AppCtx)
  if (!c) throw new Error('useApp outside provider')
  return c
}
