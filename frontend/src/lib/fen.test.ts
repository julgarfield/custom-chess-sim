import { describe, expect, it } from 'vitest'
import { boardToPlacement, buildFen, formatScore, groupMoves, parseFen, parseUci, possibleCastling, scoreToBar } from './fen'
import { applyPreset, atomImages } from './movement'

describe('fen', () => {
  it('round-trips the standard position', () => {
    const f = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
    const p = parseFen(f, 8, 8)
    expect(p.board.e1).toBe('K')
    expect(p.board.d8).toBe('q')
    expect(buildFen(p, 8, 8)).toBe(f)
  })
  it('handles 10x10 boards with two-digit ranks and runs', () => {
    const placement = 'rlnbqkbnlr/10/10/10/10/10/10/10/10/RLNBQKBNLR'
    const b = parseFen(`${placement} w - - 0 1`, 10, 10).board
    expect(b.j10).toBe('r')
    expect(b.a1).toBe('R')
    expect(boardToPlacement(b, 10, 10)).toBe(placement)
  })
  it('parses UCI moves on large boards and promotions', () => {
    expect(parseUci('a10b8')).toEqual({ from: 'a10', to: 'b8', promo: '' })
    expect(parseUci('e7e8x')).toEqual({ from: 'e7', to: 'e8', promo: 'x' })
    expect(parseUci('zz')).toBeNull()
  })
  it('groups promotion options under one destination', () => {
    const g = groupMoves(['a7a8q', 'a7a8r', 'b2b3'])
    expect(g.a7.a8).toEqual(['a7a8q', 'a7a8r'])
    expect(Object.keys(g)).toEqual(['a7', 'b2'])
  })
  it('only offers geometrically possible castling', () => {
    const b = parseFen('r3k3/8/8/8/8/8/8/SN2K2R w - - 0 1', 8, 8).board
    expect(possibleCastling(b, 8, 8)).toBe('Kq')
  })
  it('formats scores', () => {
    expect(formatScore({ cp: 123, mate: null })).toBe('+1.23')
    expect(formatScore({ cp: null, mate: -3 })).toBe('-M3')
    expect(scoreToBar({ cp: 0, mate: null })).toBeCloseTo(0.5)
    expect(scoreToBar({ cp: null, mate: 2 })).toBe(1)
  })
})

describe('movement helpers', () => {
  it('lists unique atom images', () => {
    expect(atomImages([1, 0])).toHaveLength(4)
    expect(atomImages([2, 1])).toHaveLength(8)
  })
  it('direction presets', () => {
    expect(applyPreset([2, 1], 'forward')).toHaveLength(4)
    expect(applyPreset([1, 0], 'noBack')).toHaveLength(3)
  })
})
