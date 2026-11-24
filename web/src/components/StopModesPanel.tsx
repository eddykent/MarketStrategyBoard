import { useState } from "react";

interface StopModeRow { mode: string; label: string; trades: number; skipped: number; win_rate: number | null;
  expectancy_r: number | null; total_r: number | null; worst_r: number | null; losses_beyond_2r: number;
  max_drawdown_r: number | null }
interface StopModes { modes: StopModeRow[]; timeframes: string[]; window: string; note: string; disaster: number;
  real_spreads: string[]; assumed_spreads: string[];
  spread_only_stops: { count: number; of_losses: number; then_won: number; then_lost: number; then_other: number;
    avg_r_if_kept: number | null } }

type Key = "expectancy_r" | "worst_r" | "max_drawdown_r";

/** Every stop mode on the same signals: does ignoring stops in the spread chaos help, and what does it risk? */
export function StopModesPanel({ strategyId }: { strategyId: string }) {
  const [data, setData] = useState<StopModes | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [disaster, setDisaster] = useState(2);

  const run = () => {
    setBusy(true); setError(null);
    const q = new URLSearchParams({ strategy: strategyId, disaster: String(disaster) });
    fetch("/api/plugins/backtest/stop-modes?" + q.toString())
      .then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.detail ?? r.statusText); return j; })
      .then(setData).catch((e: Error) => setError(e.message)).finally(() => setBusy(false));
  };
  const best = (key: Key, high: boolean) => {
    const vals = (data?.modes ?? []).map((m) => m[key]).filter((v): v is number => v !== null);
    return vals.length ? (high ? Math.max(...vals) : Math.min(...vals)) : null;
  };
  const cls = (m: StopModeRow, key: Key, high: boolean) => (m[key] !== null && m[key] === best(key, high) ? "num best" : "num");
  const f = (v: number | null, d = 2, sign = false) => (v === null ? "–" : (sign && v > 0 ? "+" : "") + v.toFixed(d));
  const s = data?.spread_only_stops;

  return (
    <div className="backtest">
      <div className="row-between">
        <h4>Stop modes <span className="muted small">in the spread chaos at rollover · 15m and 1h</span></h4>
        <span className="row-end">
          <label className="small muted">Disaster stop{" "}
            <select value={disaster} onChange={(e) => setDisaster(Number(e.target.value))}>
              {[1.5, 2, 3, 5].map((d) => <option key={d} value={d}>{d}x</option>)}
            </select>
          </label>
          <button className="small-btn primary" onClick={run} disabled={busy}>
            {busy ? "Comparing…" : data ? "Run again" : "Compare"}</button>
        </span>
      </div>
      {error && <p className="banner small">{error}</p>}
      {data && (
        <>
          <table className="table small">
            <thead>
              <tr><th>Stop mode</th><th className="num">Trades</th><th className="num">Win %</th><th className="num">Avg R</th>
                <th className="num">Total R</th><th className="num">Worst trade</th><th className="num">Losses below −2R</th>
                <th className="num">Max drawdown</th></tr>
            </thead>
            <tbody>
              {data.modes.map((m) => (
                <tr key={m.mode}>
                  <td>{m.label}{m.skipped > 0 && <span className="muted"> · {m.skipped.toLocaleString()} skipped</span>}</td>
                  <td className="num">{m.trades.toLocaleString()}</td>
                  <td className="num">{m.win_rate === null ? "–" : (m.win_rate * 100).toFixed(1)}</td>
                  <td className={cls(m, "expectancy_r", true)}>{f(m.expectancy_r, 3, true)}</td>
                  <td className="num">{f(m.total_r, 0, true)}</td>
                  <td className={cls(m, "worst_r", true)}>{f(m.worst_r)}</td>
                  <td className="num">{m.losses_beyond_2r.toLocaleString()}</td>
                  <td className={cls(m, "max_drawdown_r", false)}>{f(m.max_drawdown_r, 0)}R</td>
                </tr>
              ))}
            </tbody>
          </table>
          {s && (
            <p className="small">Stopped out by the spread alone (the mid price never reached the stop then):{" "}
              <strong>{s.count.toLocaleString()}</strong> of {s.of_losses.toLocaleString()} losses. Kept open on a
              mid-price stop, {s.then_won.toLocaleString()} went on to win and {s.then_lost.toLocaleString()} lost anyway
              {s.avg_r_if_kept !== null && <> (average {f(s.avg_r_if_kept, 2, true)}R instead of −1R)</>}.</p>
          )}
          <p className="muted small">
            Window: {data.window}.{" "}
            {data.assumed_spreads.length > 0 && <>Assumed spreads for {data.assumed_spreads.join(", ")} (no bid/ask stored). </>}
            {data.note}
          </p>
        </>
      )}
    </div>
  );
}
