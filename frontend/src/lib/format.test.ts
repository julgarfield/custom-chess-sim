import { describe, expect, it } from 'vitest'
import { plural, resultText, timeControl } from './format'

describe('format', () => {
  it('reads time controls from both sites', () => {
    expect(timeControl('600+5')).toBe('10+5')
    expect(timeControl('180+0')).toBe('3 min')
    expect(timeControl('30')).toBe('0.5 min')
    expect(timeControl('1/259200')).toBe('3 days')
    expect(timeControl('')).toBe('')
  })
  it('describes results', () => {
    expect(resultText({ result: '0-1', reason: 'time' })).toBe('Black won on time')
    expect(resultText({ result: '1/2-1/2', reason: 'stalemate' })).toBe('Draw by stalemate')
    expect(resultText({ result: '*', reason: '' })).toBe('Unfinished')
    expect(plural(1, 'mistake')).toBe('1 mistake')
    expect(plural(2, 'mistake')).toBe('2 mistakes')
  })
})
