import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { CoachSays } from '../components/Coach'
import { CoachChat } from '../components/CoachChat'
import { Icon } from '../components/Icons'
import { BoardStage, MoveBoard, uciArrow } from '../components/MoveBoard'
import { CLASS_META, MoveClassIcon } from '../components/MoveClassIcon'
import { parseUci } from '../lib/fen'
import { plural } from '../lib/format'
import { useApp } from '../store'
import type { Judgement, MistakeItem } from '../types'

export default function MistakesPage() {
  const { toastError } = useApp()
  const [params] = useSearchParams()
  const theme = params.get('theme'), game = params.get('game')
  const [items, setItems] = useState<MistakeItem[] | null>(null)
  const [at, setAt] = useState(0)
  const [score, setScore] = useState(0)

  const load = useCallback(() => {
    setItems(null); setAt(0); setScore(0)
    api.mistakes({ theme, game }).then(setItems).catch(toastError)
  }, [theme, game, toastError])
  useEffect(load, [load])

  if (!items) return <div className="page" />
  if (at >= items.length) {
    return (
      <div className="page narrow">
        <h1 className="hero">{items.length ? 'Set finished.' : 'Nothing to fix right now.'}</h1>
        <p className="lead">{items.length ? `You solved ${score} of ${items.length} on the first try. The ones you missed stay in today's pile.`
          : theme ? 'No positions with this theme are due.' : 'New positions appear when your games are reviewed, and old ones come back when it is time to repeat them.'}</p>
        <div className="row">
          {items.length > score && <button className="btn primary big" onClick={load}>Go again</button>}
          <Link className="btn big" to={game ? `/review/${game}` : '/train'}>{game ? 'Back to the review' : 'Back to training'}</Link>
        </div>
      </div>
    )
  }
  return <Solve key={items[at].id} item={items[at]} n={at + 1} total={items.length}
    onNext={(first) => { if (first) setScore((s) => s + 1); setAt((i) => i + 1) }} />
}

function Solve({ item, n, total, onNext }: { item: MistakeItem; n: number; total: number; onNext: (firstTry: boolean) => void }) {
  const { toastError } = useApp()
  const side = item.fen.split(' ')[1] === 'w' ? 'white' : 'black'
  const [tried, setTried] = useState<{ uci: string; fen: string; j: Judgement | null } | null>(null)
  const [recorded, setRecorded] = useState<boolean | null>(null)
  const [revealed, setRevealed] = useState(false)
  const [talking, setTalking] = useState(false)

  const record = (ok: boolean) => {
    if (recorded !== null) return
    setRecorded(ok)
    api.mistakeResult(item.id, ok).catch(toastError)
  }
  const attempt = async (uci: string) => {
    try {
      const p = await api.position(item.fen, uci)
      setTried({ uci, fen: p.fen, j: null })
      const j = await api.judge(item.fen, uci)
      setTried({ uci, fen: p.fen, j })
      record(j.correct)
    } catch (e) { toastError(e); setTried(null) }
  }
  const solved = tried?.j?.correct
  const done = solved || revealed

  return (
    <div className="page board-page">
      <BoardStage>
        <MoveBoard fen={revealed ? item.fen : tried?.fen ?? item.fen} legal={tried || revealed ? [] : item.legal} orientation={side} onMove={attempt}
          lastMove={revealed ? item.lastMove : tried?.uci ?? item.lastMove} check={!tried && item.check} arrows={revealed ? uciArrow(item.best) : []}
          badges={tried?.j && !revealed ? { [parseUci(tried.uci)!.to]: <MoveClassIcon c={tried.j} /> } : undefined} />
      </BoardStage>
      <aside className="panel-side">
        <div className="spread"><h1>Your mistakes</h1><span className="muted">{n} of {total}</span></div>
        <div className="bar"><div style={{ width: `${((n - 1) / total) * 100}%` }} /></div>
        {revealed ? (
          <CoachSays title={`The answer is ${item.bestSan}`}>
            <p>{item.explanation}</p>{item.better && <p>{item.better}</p>}
            <p className="small muted">{item.bestLine.join(' ')}</p>
          </CoachSays>
        ) : tried ? (
          !tried.j ? <CoachSays><p className="muted">Checking…</p></CoachSays>
            : solved ? (
              <CoachSays title={tried.uci === item.best ? 'Exactly right.' : 'That works too.'} tone="good">
                <p>{tried.j.coach.text}</p>
                {tried.uci !== item.best && <p className="small muted">The engine's first choice was {item.bestSan}.</p>}
              </CoachSays>
            ) : (
              <CoachSays title={tried.uci === item.played ? "That's the move from the game." : 'Not this one.'} tone="bad"><p>{tried.j.coach.text}</p></CoachSays>
            )
        ) : (
          <CoachSays title={`${side === 'white' ? 'White' : 'Black'} to move`}>
            <p>You played <b>{item.playedSan}</b> here, a {CLASS_META[item.label].name.toLowerCase()}. Find something better.</p>
          </CoachSays>
        )}
        {done ? <button className="btn primary big" autoFocus onClick={() => onNext(recorded === true)}>{n < total ? 'Next' : 'Finish'}</button> : (
          <div className="row">
            {tried?.j && <button className="btn primary grow" onClick={() => setTried(null)}>Try again</button>}
            <button className="btn grow" onClick={() => { record(false); setRevealed(true) }}>Show the answer</button>
          </div>
        )}
        {talking ? (
          <CoachChat about={{ kind: 'mistake', id: item.id, line: tried?.j ? [tried.uci] : [], revealed: !!done }}
            starters={[{ label: `Why I played ${item.playedSan}`, draft: `I played ${item.playedSan} because ` },
              done ? { label: 'How do I spot this?', send: 'How could I spot this kind of move in my games?' } : { label: 'Give me a hint', send: 'Give me a hint without telling me the move.' }]} />
        ) : <button className="btn" onClick={() => setTalking(true)}><Icon name="chat" size={17} /> Talk to the coach</button>}
        <p className="small muted">From <Link to={`/review/${item.gameId}?ply=${item.ply + 1}`}>{item.gameTitle}</Link>
          {item.box > 0 && `, solved ${plural(item.box, 'time')} in a row`}</p>
      </aside>
    </div>
  )
}
