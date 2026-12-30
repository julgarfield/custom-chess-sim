import { CLASS_META, isBad, MoveClassIcon } from './MoveClassIcon'
import type { CoachNote, MoveClassification } from '../types'

/** What the coach says about one move. */
export function CoachCard({ c, hideBetter, children }: { c: Pick<MoveClassification, 'label'> & { coach?: CoachNote | null }; hideBetter?: boolean; children?: React.ReactNode }) {
  const meta = CLASS_META[c.label]
  const note = c.coach
  return (
    <div className="coach" aria-live="polite">
      <div className="coach-head">
        <MoveClassIcon c={{ label: c.label }} size={26} />
        <strong>{note?.san}</strong>
        <span className="muted">{meta.name}</span>
      </div>
      <p>{note?.text ?? meta.name}</p>
      {note?.better && !hideBetter && <p className="coach-better"><span className="muted">{isBad(c.label) ? 'Better:' : 'Even better:'}</span> {note.better}</p>}
      {children}
    </div>
  )
}

export function CoachSays({ title, children, tone }: { title?: React.ReactNode; children?: React.ReactNode; tone?: 'good' | 'bad' }) {
  return (
    <div className={`coach ${tone ?? ''}`} aria-live="polite">
      {title && <div className="coach-head"><strong>{title}</strong></div>}
      {children}
    </div>
  )
}
