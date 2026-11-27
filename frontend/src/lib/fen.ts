/** FEN / square helpers for boards up to 12 files x 10 ranks. Pure functions (unit tested). */

export const FILES = 'abcdefghijkl'

export function squareName(file: number, rank: number): string {
  return `${FILES[file]}${rank + 1}`
}

export function parseSquare(sq: string): [number, number] {
  return [FILES.indexOf(sq[0]), parseInt(sq.slice(1), 10) - 1]
}

export type Board = Record<string, string>

export interface FenFields {
  board: Board
  turn: 'w' | 'b'
  castling: string
  ep: string
  halfmove: number
  fullmove: number
}

export function parsePlacement(placement: string, width: number, height: number): Board {
  const rows = placement.split('/')
  const board: Board = {}
  rows.forEach((row, i) => {
    const rank = height - 1 - i
    let f = 0
    let j = 0
    while (j < row.length) {
      const ch = row[j]
      if (/\d/.test(ch)) {
        let k = j
        while (k < row.length && /\d/.test(row[k])) k++
        f += parseInt(row.slice(j, k), 10)
        j = k
        continue
      }
      if (ch === '~' || ch === '+') { j++; continue }
      if (f < width) board[squareName(f, rank)] = ch
      f++
      j++
    }
  })
  return board
}

export function parseFen(fen: string, width: number, height: number): FenFields {
  const parts = fen.trim().split(/\s+/)
  return {
    board: parsePlacement(parts[0] ?? '', width, height),
    turn: parts[1] === 'b' ? 'b' : 'w',
    castling: parts[2] ?? '-',
    ep: parts[3] ?? '-',
    halfmove: parseInt(parts[4] ?? '0', 10) || 0,
    fullmove: parseInt(parts[5] ?? '1', 10) || 1,
  }
}

export function boardToPlacement(board: Board, width: number, height: number): string {
  const rows: string[] = []
  for (let r = height - 1; r >= 0; r--) {
    let row = ''
    let empty = 0
    for (let f = 0; f < width; f++) {
      const p = board[squareName(f, r)]
      if (p) {
        if (empty) { row += empty; empty = 0 }
        row += p
      } else empty++
    }
    if (empty) row += empty
    rows.push(row)
  }
  return rows.join('/')
}

export function buildFen(f: FenFields, width: number, height: number): string {
  return `${boardToPlacement(f.board, width, height)} ${f.turn} ${f.castling || '-'} ${f.ep || '-'} ${f.halfmove} ${f.fullmove}`
}

/** Castling rights that are geometrically possible (8-file boards, king on e, rooks in corners). */
export function possibleCastling(board: Board, width: number, height: number): string {
  if (width !== 8) return ''
  let s = ''
  if (board['e1'] === 'K') {
    if (board['h1'] === 'R') s += 'K'
    if (board['a1'] === 'R') s += 'Q'
  }
  if (board[`e${height}`] === 'k') {
    if (board[`h${height}`] === 'r') s += 'k'
    if (board[`a${height}`] === 'r') s += 'q'
  }
  return s
}

export function parseUci(uci: string): { from: string; to: string; promo: string } | null {
  const m = /^([a-l])(\d{1,2})([a-l])(\d{1,2})([a-z+]?)$/.exec(uci)
  if (!m) return null
  return { from: m[1] + m[2], to: m[3] + m[4], promo: m[5] }
}

/** Group legal UCI moves by origin square: { e2: { e4: ['e2e4'], ... } }. */
export function groupMoves(moves: string[]): Record<string, Record<string, string[]>> {
  const out: Record<string, Record<string, string[]>> = {}
  for (const mv of moves) {
    const p = parseUci(mv)
    if (!p) continue
    ;((out[p.from] ??= {})[p.to] ??= []).push(mv)
  }
  return out
}

export function isWhitePiece(ch: string): boolean {
  return ch === ch.toUpperCase()
}

/** Format an engine score from White's point of view. */
export function formatScore(score: { cp: number | null; mate: number | null } | null | undefined): string {
  if (!score) return '–'
  if (score.mate !== null && score.mate !== undefined) return `${score.mate > 0 ? '' : '-'}M${Math.abs(score.mate)}`
  if (score.cp === null || score.cp === undefined) return '–'
  const v = score.cp / 100
  return `${v > 0 ? '+' : ''}${v.toFixed(2)}`
}

/** Map a score to White's winning share for the eval bar (0..1). */
export function scoreToBar(score: { cp: number | null; mate: number | null } | null | undefined): number {
  if (!score) return 0.5
  if (score.mate !== null && score.mate !== undefined) return score.mate > 0 ? 1 : 0
  const cp = score.cp ?? 0
  return 1 / (1 + Math.exp(-0.00368208 * cp))
}
