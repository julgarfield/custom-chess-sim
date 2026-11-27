/** Client-side helpers for the visual movement builder (Betza logic itself lives on the server). */
import type { MoveComponent } from '../types'

export const ATOMS: { atom: [number, number]; letter: string; name: string }[] = [
  { atom: [1, 0], letter: 'W', name: 'Wazir (1,0)' },
  { atom: [1, 1], letter: 'F', name: 'Ferz (1,1)' },
  { atom: [2, 0], letter: 'D', name: 'Dabbaba (2,0)' },
  { atom: [2, 1], letter: 'N', name: 'Knight (2,1)' },
  { atom: [2, 2], letter: 'A', name: 'Alfil (2,2)' },
  { atom: [3, 0], letter: 'H', name: 'Threeleaper (3,0)' },
  { atom: [3, 1], letter: 'C', name: 'Camel (3,1)' },
  { atom: [3, 2], letter: 'Z', name: 'Zebra (3,2)' },
  { atom: [3, 3], letter: 'G', name: 'Tripper (3,3)' },
]

export const KINDS: { kind: MoveComponent['kind']; label: string; help: string }[] = [
  { kind: 'leap', label: 'Leap', help: 'Jumps directly to the target square (ignores pieces in between).' },
  { kind: 'ride', label: 'Slide', help: 'Repeats the step in a straight line until blocked (optionally limited range).' },
  { kind: 'lame', label: 'Lame leap', help: 'Leap that is blocked by a piece on the intermediate square (like a xiangqi horse).' },
  { kind: 'hop', label: 'Cannon hop', help: 'Slides, but must jump over exactly one piece (a "screen") first.' },
  { kind: 'grasshop', label: 'Grasshopper', help: 'Jumps over the first piece in the line and lands directly behind it.' },
]

const key = (a: [number, number]) => `${a[0]},${a[1]}`

export function allowedKinds(atom: [number, number]): MoveComponent['kind'][] {
  const k = key(atom)
  const out: MoveComponent['kind'][] = ['leap']
  if (['1,0', '1,1', '2,1'].includes(k)) out.push('ride')
  if (['2,1', '2,2', '3,2', '2,0'].includes(k)) out.push('lame')
  if (['1,0', '1,1'].includes(k)) out.push('hop', 'grasshop')
  return out
}

/** The (up to 8) symmetric images of an atom as [dRank, dFile]. */
export function atomImages(atom: [number, number]): [number, number][] {
  const [a, b] = atom
  const raw: [number, number][] = [[a, b], [-a, -b], [-b, a], [b, -a], [b, a], [-b, -a], [-a, b], [a, -b]]
  const seen = new Set<string>()
  return raw.filter((v) => { const k = key(v); if (seen.has(k)) return false; seen.add(k); return true })
}

export type DirPreset = 'all' | 'forward' | 'backward' | 'sideways' | 'vertical' | 'noBack' | 'noForward'

export function applyPreset(atom: [number, number], preset: DirPreset): [number, number][] {
  const imgs = atomImages(atom)
  const f = (pred: (v: [number, number]) => boolean) => imgs.filter(pred)
  switch (preset) {
    case 'all': return imgs
    case 'forward': return f((v) => v[0] > 0)
    case 'backward': return f((v) => v[0] < 0)
    case 'sideways': return f((v) => v[0] === 0)
    case 'vertical': return f((v) => v[1] === 0)
    case 'noBack': return f((v) => v[0] >= 0)
    case 'noForward': return f((v) => v[0] <= 0)
  }
}

export function newComponent(atom: [number, number] = [1, 0], kind: MoveComponent['kind'] = 'leap'): MoveComponent {
  return { atom, kind, range: null, modality: 'both', vectors: atomImages(atom) }
}

export const PRESETS: { label: string; comps: MoveComponent[] }[] = [
  { label: 'Rook', comps: [newComponent([1, 0], 'ride')] },
  { label: 'Bishop', comps: [newComponent([1, 1], 'ride')] },
  { label: 'Knight', comps: [newComponent([2, 1], 'leap')] },
  { label: 'King step', comps: [newComponent([1, 0]), newComponent([1, 1])] },
  { label: 'Camel', comps: [newComponent([3, 1])] },
  { label: 'Cannon', comps: [{ ...newComponent([1, 0], 'ride'), modality: 'move' }, { ...newComponent([1, 0], 'hop'), modality: 'capture' }] },
]

/** Rough empty-board mobility (average reachable squares from every square) for a sanity readout. */
export function mobilityLabel(n: number): string {
  if (n >= 20) return 'very high'
  if (n >= 13) return 'high'
  if (n >= 8) return 'medium'
  if (n >= 4) return 'low'
  return 'very low'
}
