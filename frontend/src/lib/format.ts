import type { GameSummary, Outcome } from '../types'

export function shortDate(seconds: number): string {
  const d = new Date(seconds * 1000)
  const sameYear = d.getFullYear() === new Date().getFullYear()
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', ...(sameYear ? {} : { year: 'numeric' }) })
}

/** "600+5" (seconds) -> "10+5"; "300" -> "5 min"; daily chess "1/259200" -> "3 days". */
export function timeControl(tc: string): string {
  const daily = /^1\/(\d+)$/.exec(tc)
  if (daily) { const d = Math.round(+daily[1] / 86400); return `${d} day${d === 1 ? '' : 's'}` }
  const m = /^(\d+)(?:\+(\d+))?$/.exec(tc)
  if (!m) return ''
  const min = +m[1] / 60
  const base = Number.isInteger(min) ? `${min}` : min.toFixed(1)
  return m[2] && +m[2] ? `${base}+${m[2]}` : `${base} min`
}

export function outcomeText(o: Outcome): string {
  return o === 'win' ? 'Won' : o === 'loss' ? 'Lost' : o === 'draw' ? 'Drew' : ''
}

export function resultText(g: Pick<GameSummary, 'result' | 'reason'>): string {
  const by = g.reason ? (['checkmate', 'resignation', 'agreement', 'repetition', 'stalemate', 'insufficient material'].includes(g.reason) ? ` by ${g.reason}` : g.reason === 'time' ? ' on time' : ` (${g.reason})`) : ''
  if (g.result === '1-0') return `White won${by}`
  if (g.result === '0-1') return `Black won${by}`
  if (g.result === '1/2-1/2') return `Draw${by}`
  return 'Unfinished'
}

export const SOURCE_NAMES = { play: 'Played here', pgn: 'PGN', chesscom: 'chess.com', lichess: 'Lichess' } as const

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
