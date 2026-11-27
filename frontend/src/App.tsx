import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { glyphUrl } from './components/PieceImage'
import BoardEditorPage from './pages/BoardEditorPage'
import ExperimentsPage from './pages/ExperimentsPage'
import PieceLabPage from './pages/PieceLabPage'
import PlayPage from './pages/PlayPage'
import { useApp } from './store'

export default function App() {
  const { health } = useApp()
  const eng = health?.engine
  return (
    <div className="app">
      <header className="topbar">
        <div className="brand"><img src={glyphUrl('w', 'n')} alt="" />Chess Sandbox</div>
        <nav className="nav">
          <NavLink to="/play">Play</NavLink>
          <NavLink to="/lab">Piece Lab</NavLink>
          <NavLink to="/editor">Board Editor</NavLink>
          <NavLink to="/experiments">Experiments</NavLink>
        </nav>
        <div className="spacer" />
        <div className="engine-pill" title={eng?.path ?? eng?.error ?? ''}>
          <span className={`dot ${eng ? (eng.ok ? 'ok' : 'bad') : ''}`} />
          {eng ? (eng.ok ? eng.name : `Engine unavailable: ${eng.error}`) : 'Connecting…'}
        </div>
      </header>
      <Routes>
        <Route path="/" element={<Navigate to="/play" replace />} />
        <Route path="/play" element={<PlayPage />} />
        <Route path="/lab" element={<PieceLabPage />} />
        <Route path="/editor" element={<BoardEditorPage />} />
        <Route path="/experiments" element={<ExperimentsPage />} />
        <Route path="*" element={<Navigate to="/play" replace />} />
      </Routes>
    </div>
  )
}
