import { parseFen } from './fen'
import type { Color } from '../types'

const VALUE: Record<string, number> = { p: 1, n: 3, b: 3, r: 5, q: 9 }
const ORDER = 'pnbrq'

const pieces = (fen: string) => Object.values(parseFen(fen, 8, 8).board)
const count = (list: string[], ch: string) => list.filter((p) => p === ch).length

/**
 * What each side has taken over a run of consecutive positions, cheapest first, and who is ahead.
 * Compares neighbouring positions, so a promotion never looks like a captured pawn.
 */
export function captured(fens: string[]): { white: string[]; black: string[]; lead: number } {
  const taken: Record<Color, string[]> = { white: [], black: [] }
  let before = pieces(fens[0])
  for (const fen of fens.slice(1)) {
    const mover: Color = fen.split(' ')[1] === 'b' ? 'white' : 'black'
    const after = pieces(fen)
    for (const p of ORDER) {
      const ch = mover === 'white' ? p : p.toUpperCase()
      if (count(after, ch) < count(before, ch)) taken[mover].push(ch)
    }
    before = after
  }
  const sort = (l: string[]) => l.sort((a, b) => ORDER.indexOf(a.toLowerCase()) - ORDER.indexOf(b.toLowerCase()))
  const lead = before.reduce((s, p) => s + (VALUE[p.toLowerCase()] ?? 0) * (p === p.toLowerCase() ? -1 : 1), 0)
  return { white: sort(taken.white), black: sort(taken.black), lead }
}
