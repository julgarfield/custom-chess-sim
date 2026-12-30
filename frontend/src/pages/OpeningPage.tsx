import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, errorText } from '../api'
import { CoachSays } from '../components/Coach'
import { BoardStage, MoveBoard, uciArrow } from '../components/MoveBoard'
import { MoveTable } from '../components/MoveTable'
import { useGuidedLine } from '../lib/useGuidedLine'
import { useApp } from '../store'
import type { OpeningLesson } from '../types'

export default function OpeningPage() {
  const { id = '' } = useParams()
  const [lesson, setLesson] = useState<OpeningLesson | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [mode, setMode] = useState<'learn' | 'practice'>('learn')
  const [run, setRun] = useState(0)
  useEffect(() => { setLesson(null); api.openingLesson(id).then(setLesson).catch((e) => setError(errorText(e))) }, [id])
  if (error) return <div className="page narrow"><p>{error}</p><Link className="btn" to="/train">Back to training</Link></div>
  if (!lesson) return <div className="page" />
  return <Lesson key={`${mode}${run}`} lesson={lesson} mode={mode} setMode={setMode} again={() => setRun(run + 1)} />
}

function Lesson({ lesson, mode, setMode, again }: { lesson: OpeningLesson; mode: 'learn' | 'practice'; setMode: (m: 'learn' | 'practice') => void; again: () => void }) {
  const { toastError } = useApp()
  const g = useGuidedLine(lesson.steps!, lesson.finalFen!, lesson.side, mode === 'learn' ? 900 : 500)
  const learn = mode === 'learn'
  const helped = !learn && !!g.wrong
  const sent = useRef(false)
  useEffect(() => {
    if (!g.finished || learn || sent.current) return
    sent.current = true
    api.logTraining('opening', lesson.id, g.misses === 0).catch(toastError)
  }, [g.finished]) // eslint-disable-line react-hooks/exhaustive-deps

  const reply = g.previous && !((g.previous.fen.split(' ')[1] === 'w') === (lesson.side === 'white')) ? g.previous : null
  return (
    <div className="page board-page">
      <BoardStage>
        <MoveBoard fen={g.fen} legal={g.mine ? g.step!.legal : []} orientation={lesson.side} onMove={g.play} check={g.step?.check}
          lastMove={g.previous?.uci} arrows={g.mine && (learn || helped) ? uciArrow(g.step!.uci) : []} />
      </BoardStage>
      <aside className="panel-side">
        <div><h1>{lesson.name}</h1><p className="muted" style={{ margin: '4px 0 0' }}>{lesson.summary}</p></div>
        <div className="seg wide">
          <button className={learn ? 'on' : ''} aria-pressed={learn} onClick={() => setMode('learn')}>Learn</button>
          <button className={learn ? '' : 'on'} aria-pressed={!learn} onClick={() => setMode('practice')}>From memory</button>
        </div>
        {g.finished ? (
          <CoachSays title={learn ? "That's the main line." : g.misses ? `Done, with ${g.misses} wrong ${g.misses === 1 ? 'try' : 'tries'}.` : 'Perfect recall.'} tone="good">
            <p>From here, keep these in mind:</p>
            <ul>{lesson.ideas.map((i) => <li key={i}>{i}</li>)}</ul>
            <div className="row">
              {learn ? <button className="btn primary" onClick={() => setMode('practice')}>Now from memory</button> : <button className="btn primary" onClick={again}>Once more</button>}
              <Link className="btn ghost" to="/train">Other openings</Link>
            </div>
          </CoachSays>
        ) : g.mine ? (
          <CoachSays title={learn ? `Play ${g.step!.san}` : helped ? `Here it's ${g.step!.san}` : 'Your move'} tone={helped ? 'bad' : undefined}>
            {learn || helped ? g.step!.note && <p>{g.step!.note}</p> : <p>What comes next?</p>}
            {learn && reply?.note && <p className="small muted">Their {reply.san}: {reply.note}</p>}
          </CoachSays>
        ) : <CoachSays><p className="muted">{g.at === 0 ? 'White starts.' : 'Your opponent answers…'}</p></CoachSays>}
        <MoveTable moves={lesson.steps!.slice(0, g.at).map((s) => ({ san: s.san }))} startFen={lesson.steps![0].fen} current={g.at} onSelect={() => { /* a lesson runs forward only */ }} />
      </aside>
    </div>
  )
}
