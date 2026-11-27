import type { EngineSettings } from '../types'

export const LEVELS: { label: string; elo: number | null; skill: number }[] = [
  { label: '1 · Novice (≈800)', elo: 800, skill: 20 },
  { label: '2 · Casual (≈1100)', elo: 1100, skill: 20 },
  { label: '3 · Club (≈1400)', elo: 1400, skill: 20 },
  { label: '4 · Strong club (≈1700)', elo: 1700, skill: 20 },
  { label: '5 · Expert (≈2000)', elo: 2000, skill: 20 },
  { label: '6 · Master (≈2300)', elo: 2300, skill: 20 },
  { label: '7 · Grandmaster (≈2600)', elo: 2600, skill: 20 },
  { label: '8 · Full strength', elo: null, skill: 20 },
]

export const THINK_TIMES = [100, 250, 500, 1000, 2000, 3000, 5000, 10000, 30000]

export function defaultEngine(): EngineSettings {
  return { skill: 20, elo: null, movetimeMs: 1000, depth: null, nodes: null, threads: 1, hashMb: 64 }
}

export function levelIndex(s: EngineSettings): number {
  if (!s.elo) return LEVELS.length - 1
  let best = 0
  LEVELS.forEach((l, i) => { if (l.elo && Math.abs(l.elo - s.elo!) < Math.abs((LEVELS[best].elo ?? 9999) - s.elo!)) best = i })
  return best
}

export function EngineSettingsForm({ value, onChange, compact = false, showLimits = true }: {
  value: EngineSettings; onChange: (v: EngineSettings) => void; compact?: boolean; showLimits?: boolean
}) {
  const lvl = levelIndex(value)
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="row nowrap">
        <label className="field grow">Strength
          <select value={lvl} onChange={(e) => {
            const l = LEVELS[+e.target.value]
            onChange({ ...value, elo: l.elo, skill: l.skill })
          }}>
            {LEVELS.map((l, i) => <option key={i} value={i}>{l.label}</option>)}
          </select>
        </label>
        <label className="field" style={{ width: 120 }}>Think time
          <select value={value.movetimeMs} onChange={(e) => onChange({ ...value, movetimeMs: +e.target.value })}>
            {[...new Set([...THINK_TIMES, value.movetimeMs])].sort((a, b) => a - b).map((t) => (
              <option key={t} value={t}>{t < 1000 ? `${t} ms` : `${t / 1000} s`}</option>
            ))}
          </select>
        </label>
      </div>
      {!compact && showLimits && (
        <details>
          <summary className="small">Advanced limits</summary>
          <div className="row" style={{ marginTop: 8 }}>
            <label className="field" style={{ width: 90 }}>Max depth
              <input type="number" min={1} max={99} value={value.depth ?? ''} placeholder="none"
                onChange={(e) => onChange({ ...value, depth: e.target.value ? +e.target.value : null })} />
            </label>
            <label className="field" style={{ width: 110 }}>Max nodes
              <input type="number" min={1} value={value.nodes ?? ''} placeholder="none"
                onChange={(e) => onChange({ ...value, nodes: e.target.value ? +e.target.value : null })} />
            </label>
            <label className="field" style={{ width: 70 }}>Threads
              <input type="number" min={1} max={64} value={value.threads}
                onChange={(e) => onChange({ ...value, threads: Math.max(1, +e.target.value || 1) })} />
            </label>
            <label className="field" style={{ width: 80 }}>Hash MB
              <input type="number" min={1} max={4096} value={value.hashMb}
                onChange={(e) => onChange({ ...value, hashMb: Math.max(1, +e.target.value || 16) })} />
            </label>
          </div>
          <p className="small muted" style={{ margin: '6px 0 0' }}>
            Strength levels use Fairy-Stockfish's UCI_Elo limiter, which is calibrated for standard chess; in custom
            variants treat it as a relative scale.
          </p>
        </details>
      )}
    </div>
  )
}
