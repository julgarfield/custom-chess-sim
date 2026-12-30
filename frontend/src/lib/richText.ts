/* The little formatting the coach uses: paragraphs, simple lists and bold. Always rendered as text, never as HTML. */
export function blocks(text: string): { list: boolean; lines: string[] }[] {
  const out: { list: boolean; lines: string[] }[] = []
  for (const para of text.trim().split(/\n\s*\n/)) {
    let cur: { list: boolean; lines: string[] } | null = null
    for (const raw of para.split('\n')) {
      const line = raw.trim()
      if (!line) continue
      const item = line.match(/^(?:[-•*]|\d\.)\s+(?!(?:[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8]|O-O))(.*)$/)
      if (item) {
        if (!cur?.list) out.push((cur = { list: true, lines: [] }))
        cur.lines.push(item[1])
      } else if (cur && !cur.list) cur.lines[0] += ` ${line}`
      else out.push((cur = { list: false, lines: [line] }))
    }
  }
  return out
}

export function spans(line: string): { t: string; b: boolean }[] {
  return line.split(/(\*\*[^*]+\*\*)/).filter(Boolean)
    .map((t) => (/^\*\*[^*]+\*\*$/.test(t) ? { t: t.slice(2, -2), b: true } : { t, b: false }))
}
