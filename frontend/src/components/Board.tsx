import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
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
  /** let the user draw arrows / highlight squares (right-click drag, or double-click then drag) */
  drawable?: boolean
}

type Arrow = { from: string; to: string; color?: string }

/** chess.com-style annotation colours: plain, Shift, Ctrl/Cmd, Alt */
export const ANNOTATION_COLORS = {
  default: 'rgba(240, 160, 40, 0.85)',
  shift: 'rgba(110, 190, 70, 0.85)',
  ctrl: 'rgba(225, 65, 55, 0.85)',
  alt: 'rgba(60, 140, 235, 0.85)',
}

function annotationColor(e: { shiftKey: boolean; ctrlKey: boolean; metaKey: boolean; altKey: boolean }): string {
  if (e.altKey) return ANNOTATION_COLORS.alt
  if (e.ctrlKey || e.metaKey) return ANNOTATION_COLORS.ctrl
  if (e.shiftKey) return ANNOTATION_COLORS.shift
  return ANNOTATION_COLORS.default
}

interface DrawState { from: string; to: string; color: string }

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
  const uid = useId().replace(/:/g, '')
  const [userArrows, setUserArrows] = useState<Arrow[]>([])
  const [userMarks, setUserMarks] = useState<Record<string, string>>({})
  const [drawing, setDrawing] = useState<DrawState | null>(null)
  const drawRef = useRef<DrawState | null>(null)
  drawRef.current = drawing
  const clearTimer = useRef<number | null>(null)

  // clear selection (and the user's annotations) if the position changes under us
  const boardKey = useMemo(() => JSON.stringify(board), [board])
  useEffect(() => { setSelected(null) }, [boardKey, p.dests])
  useEffect(() => { setUserArrows([]); setUserMarks({}) }, [boardKey])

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

  const startDrawing = (e: React.PointerEvent, sq: string) => {
    if (clearTimer.current) { clearTimeout(clearTimer.current); clearTimer.current = null }
    setSelected(null)
    setDrag(null)
    setDrawing({ from: sq, to: sq, color: annotationColor(e) })
  }

  const onPointerDown = (e: React.PointerEvent, sq: string) => {
    if (p.drawable) {
      // right button, or the second press of a double-click, draws an annotation
      if (e.button === 2 || (e.button === 0 && e.detail >= 2)) {
        e.preventDefault()
        startDrawing(e, sq)
        return
      }
      // a plain click clears annotations (delayed, so a double-click can keep drawing)
      if (e.button === 0 && (userArrows.length || Object.keys(userMarks).length)) {
        if (clearTimer.current) clearTimeout(clearTimer.current)
        clearTimer.current = window.setTimeout(() => {
          setUserArrows([]); setUserMarks({}); clearTimer.current = null
        }, 300)
      }
    }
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

  useEffect(() => {
    if (!drawing) return
    const move = (e: PointerEvent) => {
      const d = drawRef.current
      const to = squareAt(e.clientX, e.clientY)
      if (d && to && to !== d.to) setDrawing({ ...d, to })
    }
    const up = () => {
      const d = drawRef.current
      setDrawing(null)
      if (!d) return
      suppressClick.current = true
      setTimeout(() => { suppressClick.current = false }, 0)
      if (d.from === d.to) {
        setUserMarks((m) => {
          const n = { ...m }
          if (n[d.from] === d.color) delete n[d.from]
          else n[d.from] = d.color
          return n
        })
      } else {
        setUserArrows((as) => {
          const i = as.findIndex((a) => a.from === d.from && a.to === d.to)
          if (i >= 0 && as[i].color === d.color) return as.filter((_, j) => j !== i)
          return [...as.filter((_, j) => j !== i), { from: d.from, to: d.to, color: d.color }]
        })
      }
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    return () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up) }
  }, [drawing !== null, squareAt]) // eslint-disable-line react-hooks/exhaustive-deps

  const targets = selected && !p.freeEdit ? (p.dests?.[selected] ?? []) : []

  const cx = (f: number) => (orientation === 'white' ? f : W - 1 - f) + 0.5
  const cy = (r: number) => (orientation === 'white' ? H - 1 - r : r) + 0.5
  const renderArrow = (a: Arrow, key: string, opacity = 1) => {
    const [ff, fr] = parseSquare(a.from)
    const [tf, tr] = parseSquare(a.to)
    const x1 = cx(ff), y1 = cy(fr), x2 = cx(tf), y2 = cy(tr)
    const dx = x2 - x1, dy = y2 - y1
    const knight = (Math.abs(dx) === 1 && Math.abs(dy) === 2) || (Math.abs(dx) === 2 && Math.abs(dy) === 1)
    // knight moves are drawn as an L: along the long leg first, then the short one
    const corner = knight ? (Math.abs(dx) > Math.abs(dy) ? [x2, y1] : [x1, y2]) : null
    const [sx, sy] = corner ?? [x1, y1]
    const len = Math.hypot(x2 - sx, y2 - sy) || 1
    const ex = x2 - ((x2 - sx) / len) * 0.3, ey = y2 - ((y2 - sy) / len) * 0.3
    const color = a.color ?? 'rgba(60,140,240,.75)'
    const id = `ah-${uid}-${key}`
    const d = corner ? `M${x1},${y1} L${corner[0]},${corner[1]} L${ex},${ey}` : `M${x1},${y1} L${ex},${ey}`
    return (
      <g key={key} opacity={opacity}>
        <defs>
          <marker id={id} markerWidth="3" markerHeight="3" refX="1.5" refY="1.5" orient="auto">
            <path d="M0,0 L3,1.5 L0,3 z" fill={color} />
          </marker>
        </defs>
        <path d={d} fill="none" stroke={color} strokeWidth={0.16} strokeLinecap="round" strokeLinejoin="round" markerEnd={`url(#${id})`} />
      </g>
    )
  }
  const arrowEls = [
    ...(p.arrows ?? []).map((a, i) => renderArrow(a, `p${i}`)),
    ...userArrows.map((a, i) => renderArrow(a, `u${i}`)),
    ...(drawing && drawing.to !== drawing.from ? [renderArrow(drawing, 'draw', 0.6)] : []),
  ]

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
            {userMarks[sq] && <span className="umark" style={{ background: userMarks[sq] }} />}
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
