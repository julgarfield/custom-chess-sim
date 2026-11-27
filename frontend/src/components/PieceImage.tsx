import type { PieceDef } from '../types'

const glyphs = import.meta.glob('../assets/pieces/*.svg', { eager: true, query: '?url', import: 'default' }) as Record<string, string>

export function glyphUrl(color: 'w' | 'b', role: string): string | undefined {
  return glyphs[`../assets/pieces/${color}${role.toUpperCase()}.svg`]
}

interface Props {
  piece?: PieceDef | null
  white: boolean
  letter?: string // fallback text when the piece is unknown
  className?: string
  style?: React.CSSProperties
}

/** Renders any piece: standard glyph (+badge), letter disc, or uploaded image. */
export function PieceImage({ piece, white, letter, className, style }: Props) {
  const cls = className ?? 'piece'
  if (!piece) {
    return <LetterDisc text={(letter ?? '?').toUpperCase()} white={white} className={cls} style={style} color="#888" />
  }
  const v = piece.visual
  if (v.kind === 'image' && v.image) {
    const src = !white && v.imageBlack ? v.imageBlack : v.image
    const filter = !white && !v.imageBlack ? 'brightness(0.32) contrast(1.2)' : undefined
    return <img src={src} className={cls} style={{ ...style, filter, objectFit: 'contain' }} draggable={false} alt={piece.name} />
  }
  if (v.kind === 'glyph' && v.base) {
    const url = glyphUrl(white ? 'w' : 'b', v.base)
    return (
      <div className={cls} style={{ position: 'relative', ...style }}>
        <img src={url} style={{ width: '100%', height: '100%' }} draggable={false} alt={piece.name} />
        {v.text && !piece.builtin && (
          <svg viewBox="0 0 100 100" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}>
            <circle cx="77" cy="22" r="19" fill={v.color ?? '#5b9df0'} stroke="#111" strokeWidth="3" />
            <text x="77" y="23" textAnchor="middle" dominantBaseline="central" fontSize={v.text.length > 1 ? 18 : 24}
              fontWeight="700" fill="#fff" fontFamily="system-ui, sans-serif">{v.text}</text>
          </svg>
        )}
      </div>
    )
  }
  return <LetterDisc text={v.text || piece.letter.toUpperCase()} white={white} className={cls} style={style} color={v.color ?? '#5b9df0'} />
}

function LetterDisc({ text, white, className, style, color }: { text: string; white: boolean; className: string; style?: React.CSSProperties; color: string }) {
  const fill = white ? '#f7f7f5' : '#2a2c30'
  const ink = white ? '#1b1d21' : '#f2f2f2'
  return (
    <svg viewBox="0 0 100 100" className={className} style={style}>
      <circle cx="50" cy="50" r="40" fill={fill} stroke={color} strokeWidth="7" />
      <circle cx="50" cy="50" r="44" fill="none" stroke="#111" strokeWidth="2" />
      <text x="50" y="52" textAnchor="middle" dominantBaseline="central" fontSize={text.length > 2 ? 28 : text.length > 1 ? 34 : 44}
        fontWeight="700" fill={ink} fontFamily="system-ui, sans-serif">{text}</text>
    </svg>
  )
}
