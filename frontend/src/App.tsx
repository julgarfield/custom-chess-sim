import { useEffect, useState } from 'react'
import { api } from './api'
import { ChatGPTWelcome } from './components/ChatGPT'
import { Link, NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { Icon, type IconName } from './components/Icons'
import { glyphUrl } from './components/PieceImage'
import AnalysisPage from './pages/AnalysisPage'
import BoardEditorPage from './pages/BoardEditorPage'
import EndgamePage from './pages/EndgamePage'
import ExperimentsPage from './pages/ExperimentsPage'
import GamesPage from './pages/GamesPage'
import HomePage from './pages/HomePage'
import InsightsPage from './pages/InsightsPage'
import LabPlayPage from './pages/LabPlayPage'
import MistakesPage from './pages/MistakesPage'
import OpeningPage from './pages/OpeningPage'
import PieceLabPage from './pages/PieceLabPage'
import PlayPage from './pages/PlayPage'
import ReviewPage from './pages/ReviewPage'
import SettingsPage from './pages/SettingsPage'
import TacticsPage from './pages/TacticsPage'
import TrainPage from './pages/TrainPage'
import { useApp } from './store'

export const APP_NAME = 'Tempo'

const NAV: { to: string; icon: IconName; label: string }[] = [
  { to: '/', icon: 'home', label: 'Home' },
  { to: '/play', icon: 'play', label: 'Play' },
  { to: '/review', icon: 'review', label: 'Review' },
  { to: '/train', icon: 'train', label: 'Train' },
  { to: '/insights', icon: 'insights', label: 'Insights' },
]

export default function App() {
  const { health } = useApp()
  const { pathname } = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  const engine = health?.engine
  const [update, setUpdate] = useState<string | null>(null)
  useEffect(() => { api.version(true).then((v) => setUpdate(v.installed ? v.update : null)).catch(() => undefined) }, [])
  return (
    <div className="shell">
      <nav className="side" aria-label="Main">
        <Link to="/" className="side-brand"><img src={glyphUrl('w', 'n')} alt="" /><span>{APP_NAME}</span></Link>
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.to === '/'} className="side-link"><Icon name={n.icon} /><span>{n.label}</span></NavLink>
        ))}
        <div className="side-gap" />
        <NavLink to="/lab" className="side-link minor"><Icon name="lab" /><span>Variant Lab</span></NavLink>
        <NavLink to="/settings" className="side-link minor"><Icon name="settings" /><span>Settings</span>{update && <span className="dot" title={`Version ${update} is available`} aria-label="Update available" />}</NavLink>
      </nav>
      <main className="main">
        {engine && !engine.ok && (
          <div className="banner error" style={{ margin: 20 }}>
            The chess engine isn't available, so playing and reviewing won't work. {engine.error}
          </div>
        )}
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/play" element={<PlayPage />} />
          <Route path="/review" element={<GamesPage />} />
          <Route path="/review/:id" element={<ReviewPage />} />
          <Route path="/analysis" element={<AnalysisPage />} />
          <Route path="/train" element={<TrainPage />} />
          <Route path="/train/mistakes" element={<MistakesPage />} />
          <Route path="/train/tactics/:theme" element={<TacticsPage />} />
          <Route path="/train/openings/:id" element={<OpeningPage />} />
          <Route path="/train/endgames/:id" element={<EndgamePage />} />
          <Route path="/insights" element={<InsightsPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/lab" element={<LabLayout />}>
            <Route index element={<Navigate to="play" replace />} />
            <Route path="play" element={<LabPlayPage />} />
            <Route path="pieces" element={<PieceLabPage />} />
            <Route path="editor" element={<BoardEditorPage />} />
            <Route path="experiments" element={<ExperimentsPage />} />
          </Route>
          {/* addresses from before the lab had its own section */}
          <Route path="/editor" element={<Navigate to="/lab/editor" replace />} />
          <Route path="/experiments" element={<Navigate to="/lab/experiments" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <ChatGPTWelcome />
    </div>
  )
}

function LabLayout() {
  return (
    <div className="lab">
      <header className="lab-head">
        <div>
          <h1>Variant Lab</h1>
          <p className="muted">Invent pieces, build your own setups, and play them. Nothing here affects your training.</p>
        </div>
        <nav className="pills" aria-label="Variant Lab">
          <NavLink to="/lab/play">Play</NavLink>
          <NavLink to="/lab/pieces">Pieces</NavLink>
          <NavLink to="/lab/editor">Board editor</NavLink>
          <NavLink to="/lab/experiments">Experiments</NavLink>
        </nav>
      </header>
      <Outlet />
    </div>
  )
}
