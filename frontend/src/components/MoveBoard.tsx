import { useMemo, useState } from 'react'
import { groupMoves, parseFen, parseUci } from '../lib/fen'
import { Board, type BoardProps } from './Board'
import { glyphUrl } from './PieceImage'
import type { Color } from '../types'

export function renderStandardPiece(ch: string, className: string) {
  return <img src={glyphUrl(ch === ch.toUpperCase() ? 'w' : 'b', ch)} className={className} draggable={false} alt="" />
}

export const GREEN = 'rgba(120, 190, 80, 0.9)'
export const BLUE = 'rgba(80, 160, 235, 0.9)'
export const RED = 'rgba(225, 85, 70, 0.85)'

export function uciArrow(uci: string | null | undefined, color = GREEN) {
  const p = uci ? parseUci(uci) : null
  return p ? [{ from: p.from, to: p.to, color }] : []
}

interface Props extends Pick<BoardProps, 'arrows' | 'badges' | 'marks'> {
  fen: string
  /** legal moves in UCI; leave empty to make the board read-only */
  legal?: string[]
  onMove?: (uci: string) => void
  orientation: Color
  lastMove?: string | null
  check?: boolean
}

/** The standard-chess board: takes a FEN and UCI moves, and handles promotion choices. */
export function MoveBoard({ fen, legal, onMove, orientation, lastMove, check, ...rest }: Props) {
  const [promo, setPromo] = useState<string[] | null>(null)
  const { board, turn } = useMemo(() => parseFen(fen, 8, 8), [fen])
  const dests = useMemo(() => Object.fromEntries(
    Object.entries(groupMoves(legal ?? [])).map(([f, t]) => [f, Object.keys(t)])), [legal])
  const last = useMemo(() => {
    const p = lastMove ? parseUci(lastMove) : null
    return p ? [p.from, p.to] as [string, string] : null
  }, [lastMove])
  const king = check ? Object.keys(board).find((s) => board[s] === (turn === 'w' ? 'K' : 'k')) ?? null : null

  const move = (from: string, to: string) => {
    const options = groupMoves(legal ?? [])[from]?.[to] ?? []
    if (options.length > 1) setPromo(['q', 'n', 'r', 'b'].map((x) => options.find((o) => o.endsWith(x))!).filter(Boolean))
    else if (options[0]) onMove?.(options[0])
  }

  return (
    <Board
      width={8} height={8} board={board} orientation={orientation} renderPiece={renderStandardPiece}
      dests={dests} onMove={move} lastMove={last} check={king} drawable {...rest}
      overlay={promo && (
        <div className="promo-overlay" onClick={() => setPromo(null)}>
          <div className="promo-box" onClick={(e) => e.stopPropagation()}>
            {promo.map((m) => (
              <button key={m} aria-label={`Promote to ${m.slice(-1)}`} onClick={() => { setPromo(null); onMove?.(m) }}>
                {renderStandardPiece(turn === 'w' ? m.slice(-1).toUpperCase() : m.slice(-1), 'piece')}
              </button>
            ))}
          </div>
        </div>
      )}
    />
  )
}

/** Board plus player strips / eval bar, sized to fit the window. */
export function BoardStage({ top, bottom, bar, children }: { top?: React.ReactNode; bottom?: React.ReactNode; bar?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="stage">
      {top}
      <div className="stage-row">{bar}<div className="stage-board">{children}</div></div>
      {bottom}
    </div>
  )
}
