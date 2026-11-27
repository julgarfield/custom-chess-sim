import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { squareName, parseSquare, isWhitePiece, type Board as BoardMap } from '../lib/fen'

export type HintKind = 'dot' | 'cap' | 'move-only' | 'cap-only' | 'both' | 'reach'

export interface BoardProps {
  width: number
  height: number
  board: BoardMap
  orientation?: 'white' | 'black'
  renderPiece: (ch: string, className: string) => React.ReactNode
  /** from-square -> destination squares (enables moving pieces). */
  dests?: Record<string, string[]>
  onMove?: (from: string, to: string) => void
  /** editor mode: every piece is draggable anywhere; dropping outside removes */
  freeEdit?: boolean
  onEditMove?: (from: string, to: string | null) => void
  onSquareClick?: (sq: string, ev: React.MouseEvent) => void
  onSquareContext?: (sq: string) => void
  onExternalDrop?: (sq: string, data: string) => void
  lastMove?: [string, string] | null
  check?: string | null
  hints?: Record<string, HintKind>
  marks?: string[]
  arrows?: { from: string; to: string; color?: string }[]
  /** small overlay (e.g. a move-classification icon) in the top-right corner of a square */
  badges?: Record<string, React.ReactNode>
  maxWidth?: number | string
  coordinates?: boolean
  overlay?: React.ReactNode
}

interface DragState { from: string; ch: string; x: number; y: number; size: number; moved: boolean }

export function Board(p: BoardProps) {
  const { width: W, height: H, board, orientation = 'white' } = p
  const ref = useRef<HTMLDivElement>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const [drag, setDrag] = useState<DragState | null>(null)
  const [dropHover, setDropHover] = useState<string | null>(null)
  const dragRef = useRef<DragState | null>(null)
  dragRef.current = drag
  const suppressClick = useRef(false)

  // clear selection if the position changes under us
  const boardKey = useMemo(() => JSON.stringify(board), [board])
  useEffect(() => { setSelected(null) }, [boardKey, p.dests])

  const squares = useMemo(() => {
    const out: { sq: string; light: boolean; f: number; r: number }[] = []
    for (let row = 0; row < H; row++) {
      for (let col = 0; col < W; col++) {
        const r = orientation === 'white' ? H - 1 - row : row
        const f = orientation === 'white' ? col : W - 1 - col
        out.push({ sq: squareName(f, r), light: (f + r) % 2 === 1, f, r })
      }
    }
    return out
  }, [W, H, orientation])

  const squareAt = useCallback((x: number, y: number): string | null => {
    const el = ref.current
    if (!el) return null
    const rect = el.getBoundingClientRect()
    if (x < rect.left || x >= rect.right || y < rect.top || y >= rect.bottom) return null
    const col = Math.floor(((x - rect.left) / rect.width) * W)
    const row = Math.floor(((y - rect.top) / rect.height) * H)
    const r = orientation === 'white' ? H - 1 - row : row
    const f = orientation === 'white' ? col : W - 1 - col
    return squareName(f, r)
  }, [W, H, orientation])

  const canPick = (sq: string) => {
    if (!board[sq]) return false
    if (p.freeEdit) return true
    return !!p.dests?.[sq]?.length
  }

  const tryMove = (from: string, to: string): boolean => {
    if (p.freeEdit) {
      if (from !== to) p.onEditMove?.(from, to)
      return from !== to
    }
    if (p.dests?.[from]?.includes(to)) {
      p.onMove?.(from, to)
      return true
    }
    return false
  }

  const onPointerDown = (e: React.PointerEvent, sq: string) => {
    if (e.button !== 0) return
    if (!p.freeEdit && selected && selected !== sq && p.dests?.[selected]?.includes(sq)) {
      if (tryMove(selected, sq)) { setSelected(null); return }
    }
    if (!canPick(sq)) {
      setSelected(null)
      return
    }
    const rect = ref.current!.getBoundingClientRect()
    const size = rect.width / W
    if (!p.freeEdit) setSelected(sq)
    setDrag({ from: sq, ch: board[sq], x: e.clientX, y: e.clientY, size, moved: false })
    ;(e.target as HTMLElement).setPointerCapture?.(e.pointerId)
  }

  useEffect(() => {
    if (!drag) return
    const move = (e: PointerEvent) => {
      const d = dragRef.current
      if (!d) return
      const moved = d.moved || Math.hypot(e.clientX - d.x, e.clientY - d.y) > 4
      setDrag({ ...d, x: e.clientX, y: e.clientY, moved })
    }
    const up = (e: PointerEvent) => {
      const d = dragRef.current
      setDrag(null)
      if (!d || !d.moved) return
      suppressClick.current = true
      setTimeout(() => { suppressClick.current = false }, 0)
      const to = squareAt(e.clientX, e.clientY)
      if (to === null) {
        if (p.freeEdit) { p.onEditMove?.(d.from, null); setSelected(null) }
        return
      }
      if (to !== d.from && tryMove(d.from, to)) setSelected(null)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    return () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up) }
  }, [drag !== null, squareAt]) // eslint-disable-line react-hooks/exhaustive-deps

  const targets = selected && !p.freeEdit ? (p.dests?.[selected] ?? []) : []

  const arrowEls = (p.arrows ?? []).map((a, i) => {
    const [ff, fr] = parseSquare(a.from)
    const [tf, tr] = parseSquare(a.to)
    const cx = (f: number) => (orientation === 'white' ? f : W - 1 - f) + 0.5
    const cy = (r: number) => (orientation === 'white' ? H - 1 - r : r) + 0.5
    const x1 = cx(ff), y1 = cy(fr), x2 = cx(tf), y2 = cy(tr)
    const len = Math.hypot(x2 - x1, y2 - y1) || 1
    const ex = x2 - ((x2 - x1) / len) * 0.3, ey = y2 - ((y2 - y1) / len) * 0.3
    const color = a.color ?? 'rgba(60,140,240,.75)'
    return (
      <g key={i}>
        <defs>
          <marker id={`ah${i}`} markerWidth="3" markerHeight="3" refX="1.5" refY="1.5" orient="auto">
            <path d="M0,0 L3,1.5 L0,3 z" fill={color} />
          </marker>
        </defs>
        <line x1={x1} y1={y1} x2={ex} y2={ey} stroke={color} strokeWidth={0.16} strokeLinecap="round" markerEnd={`url(#ah${i})`} />
      </g>
    )
  })

  return (
    <div
      ref={ref}
      className="board"
      style={{ gridTemplateColumns: `repeat(${W}, minmax(0, 1fr))`, gridTemplateRows: `repeat(${H}, minmax(0, 1fr))`, aspectRatio: `${W} / ${H}`, maxWidth: p.maxWidth }}
      onContextMenu={(e) => e.preventDefault()}
    >
      {squares.map(({ sq, light, f, r }) => {
        const ch = board[sq]
        const cls = ['sq', light ? 'light' : 'dark']
        if (p.lastMove && (p.lastMove[0] === sq || p.lastMove[1] === sq)) cls.push('last')
        if (selected === sq) cls.push('sel')
        if (p.marks?.includes(sq)) cls.push('mark')
        if (p.check === sq) cls.push('check')
        if (dropHover === sq) cls.push('drop-hover')
        const showFile = p.coordinates !== false && (orientation === 'white' ? r === 0 : r === H - 1)
        const showRank = p.coordinates !== false && (orientation === 'white' ? f === 0 : f === W - 1)
        const hint = p.hints?.[sq] ?? (targets.includes(sq) ? (ch ? 'cap' : 'dot') : undefined)
        return (
          <div
            key={sq}
            className={cls.join(' ')}
            data-square={sq}
            onPointerDown={(e) => onPointerDown(e, sq)}
            onClick={(e) => { if (!suppressClick.current) p.onSquareClick?.(sq, e) }}
            onContextMenu={(e) => { e.preventDefault(); p.onSquareContext?.(sq) }}
            onDragOver={p.onExternalDrop ? (e) => { e.preventDefault(); setDropHover(sq) } : undefined}
            onDragLeave={p.onExternalDrop ? () => setDropHover((h) => (h === sq ? null : h)) : undefined}
            onDrop={p.onExternalDrop ? (e) => {
              e.preventDefault(); setDropHover(null)
              const data = e.dataTransfer.getData('text/plain')
              if (data) p.onExternalDrop!(sq, data)
            } : undefined}
          >
            {ch && p.renderPiece(ch, `piece${drag?.moved && drag.from === sq ? ' dragging-src' : ''}`)}
            {hint && <span className={`hint ${hint === 'dot' ? '' : hint}`} />}
            {p.badges?.[sq] && <span className="sq-badge">{p.badges[sq]}</span>}
            {showFile && <span className="coord file">{sq[0]}</span>}
            {showRank && <span className="coord rank">{sq.slice(1)}</span>}
          </div>
        )
      })}
      {arrowEls.length > 0 && (
        <svg className="arrows" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">{arrowEls}</svg>
      )}
      {drag?.moved && (
        <div className="drag-ghost" style={{ left: drag.x, top: drag.y, width: drag.size, height: drag.size }}>
          {p.renderPiece(drag.ch, 'piece')}
        </div>
      )}
      {p.overlay}
    </div>
  )
}

export function pieceColorOf(ch: string): 'white' | 'black' {
  return isWhitePiece(ch) ? 'white' : 'black'
}
