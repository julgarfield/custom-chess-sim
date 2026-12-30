import { useEffect, useRef } from 'react'
import { CLASS_META, MoveClassIcon } from './MoveClassIcon'
import type { MoveLabel } from '../types'

/** Two-column move list. ``current`` is the number of moves played in the shown position. */
export function MoveTable({ moves, startFen, current, onSelect, quiet }: {
  moves: { san: string; label?: MoveLabel | null }[]; startFen: string; current: number; onSelect: (ply: number) => void
  /** only show icons for moves worth noticing */
  quiet?: boolean
}) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = box.current?.querySelector<HTMLElement>('.cur')
    const b = box.current
    if (el && b) {
      const top = el.offsetTop // .moves is the offset parent
      if (top < b.scrollTop || top + el.offsetHeight > b.scrollTop + b.clientHeight) b.scrollTop = top - b.clientHeight / 2
    }
  }, [current, moves.length])
  const blackFirst = startFen.split(' ')[1] === 'b'
  const first = parseInt(startFen.split(' ')[5] ?? '1', 10) || 1
  const cells: (number | null)[] = [...(blackFirst ? [null] : []), ...moves.map((_, i) => i)]
  const rows = Array.from({ length: Math.ceil(cells.length / 2) }, (_, i) => [cells[2 * i], cells[2 * i + 1]])
  return (
    <div className="moves" ref={box}>
      {rows.length === 0 && <div className="empty small">Moves will appear here.</div>}
      {rows.map((r, i) => (
        <div className="moves-row" key={i}>
          <span className="moves-no">{first + i}.</span>
          {r.map((idx, j) => {
            if (idx == null) return <span key={j} className="moves-cell">{j === 0 ? '…' : ''}</span>
            const label = moves[idx].label
            const show = label && !(quiet && ['book', 'best', 'excellent', 'good', 'forced'].includes(label))
            return (
              <button key={j} className={`moves-cell ${current === idx + 1 ? 'cur' : ''}`} onClick={() => onSelect(idx + 1)}
                style={show ? { color: CLASS_META[label].color } : undefined}>
                {moves[idx].san}{show && <MoveClassIcon c={{ label }} size={15} />}
              </button>
            )
          })}
        </div>
      ))}
    </div>
  )
}
