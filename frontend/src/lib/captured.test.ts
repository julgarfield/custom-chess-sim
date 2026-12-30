import { describe, expect, it } from 'vitest'
import { captured } from './captured'

describe('captured pieces', () => {
  it('lists what each side took and who is ahead', () => {
    expect(captured([
      'rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2',
      'rnbqkbnr/ppp1pppp/8/3P4/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2',
      'rnb1kbnr/ppp1pppp/8/3q4/8/8/PPPP1PPP/RNBQKBNR w KQkq - 0 3',
      'rnb1kbnr/ppp1pppp/8/3q4/8/2N5/PPPP1PPP/R1BQKBNR b KQkq - 1 3',
    ])).toEqual({ white: ['p'], black: ['P'], lead: 0 })
  })
  it('does not count a promoted pawn, but does count what it took', () => {
    expect(captured(['1n2k3/P7/8/8/8/8/8/4K3 w - - 0 1', '1Q2k3/8/8/8/8/8/8/4K3 b - - 0 1']))
      .toEqual({ white: ['n'], black: [], lead: 9 })
  })
  it('handles en passant and a single position', () => {
    expect(captured(['4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1', '4k3/8/3P4/8/8/8/8/4K3 b - - 0 1']).white).toEqual(['p'])
    expect(captured(['4k3/8/8/8/8/8/8/4K3 w - - 0 1'])).toEqual({ white: [], black: [], lead: 0 })
  })
})
