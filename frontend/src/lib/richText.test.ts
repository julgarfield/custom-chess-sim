import { describe, expect, it } from 'vitest'
import { blocks, spans } from './richText'

describe('rich text', () => {
  it('splits paragraphs and lists', () => {
    expect(blocks('One\ntwo\n\n- a\n- b\n\n1. c')).toEqual([
      { list: false, lines: ['One two'] }, { list: true, lines: ['a', 'b'] }, { list: true, lines: ['c'] },
    ])
  })
  it('keeps chess move numbers as text', () => {
    expect(blocks('12. Nf3 is best')).toEqual([{ list: false, lines: ['12. Nf3 is best'] }])
  })
  it('marks bold and leaves unfinished marks alone', () => {
    expect(spans('play **Nf3** now')).toEqual([{ t: 'play ', b: false }, { t: 'Nf3', b: true }, { t: ' now', b: false }])
    expect(spans('play **Nf')).toEqual([{ t: 'play **Nf', b: false }])
  })
})
