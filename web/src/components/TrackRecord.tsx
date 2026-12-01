import { useEffect, useState } from "react";
import { api, type Signal, type StrategyStats, type TrackRecordResult } from "../api";
import { label } from "../instruments";

const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);

/**
 * The track record box in a signal's reasons.
 * Free app: a locked teaser with how many live signals have been logged (that much is free).
 * With the MarketStrategyBoard Backtest add-on installed: whatever the add-on reports.
 */
export function TrackRecord({ signal }: { signal: Signal }) {
  const [stats, setStats] = useState<StrategyStats | null>(null);
  const [record, setRecord] = useState<TrackRecordResult | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    const q = { strategy: signal.strategy, pair: signal.pair, timeframe: signal.timeframe, signal: signal.signal };
    api.strategyStats(q)
      .then((s) => {
        if (!alive) return;
        setStats(s);
        if (s.track_record === "available") {
          api.trackRecord(q).then((r) => alive && setRecord(r)).catch(() => alive && setFailed(true));
        }
      })
      .catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, [signal]);

  const where = `${label(signal.pair)} ${signal.timeframe}`;
  return (
    <div>
      {/* no heading: it sits under the "Track record" tab, which said it already (UI review 2026-12-01) */}
      {failed && <p className="muted">Couldn't load the track record.</p>}
      {!stats && !failed && <p className="muted">Loading…</p>}
      {stats && (
        <p>
          <strong>{stats.logged}</strong> live <em>{signal.signal}</em> signal{stats.logged === 1 ? "" : "s"} logged
          on {where} by <strong>{signal.strategy}</strong> so far.
        </p>
      )}
      {stats?.track_record === "locked" && (
        <p className="locked">
          <span aria-hidden="true">🔒</span> How often they worked, versus a coin flip and after spread, is in{" "}
          <strong>MarketStrategyBoard Backtest</strong> (add-on).
        </p>
      )}
      {stats?.track_record === "available" && !record && !failed && (
        <p className="muted small">Working it out (the first time takes a few seconds)…</p>
      )}
      {record && <p>{record.summary}{record.updating && (
        <span className="muted small" title="Shown straight away; the board is working out the new candles in the background and will have them on the next look."> (from before the last refresh; updating…)</span>)}</p>}
      {record?.rows && record.rows.length > 0 && (
        <table className="track-record">
          <thead>
            <tr><th scope="col"></th><th scope="col" className="num">Won</th><th scope="col" className="num">Trades</th>
                <th scope="col" className="num" title="Average result per trade, in units of the 1 ATR risked">Per trade</th></tr>
          </thead>
          <tbody>
            {record.rows.map((r) => (
              <tr key={r.label} title={r.verdict ?? undefined}>
                <th scope="row">{r.label}</th>
                <td className="num">
                  {pct(r.win_rate)}
                  {r.range && r.range[0] != null && <span className="muted small"> ({pct(r.range[0])}–{pct(r.range[1])})</span>}
                </td>
                <td className="num">{r.cases == null ? "" : r.cases.toLocaleString()}{r.open ? <span className="muted small"> +{r.open} open</span> : null}</td>
                <td className="num">{r.expectancy_r == null ? "" : `${r.expectancy_r > 0 ? "+" : ""}${r.expectancy_r.toFixed(2)}R`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {record?.by_quality && record.by_quality.length > 0 && (
        <details className="by-quality">
          <summary className="small"><strong>By pattern quality</strong>{" "}
            <span className="muted">does a better-looking pattern do better? (thirds of this strategy's backtest)</span></summary>
          <table className="track-record">
            <thead><tr><th scope="col">Metric</th><th scope="col" className="num">Lowest third</th>
              <th scope="col" className="num">Middle</th><th scope="col" className="num">Highest third</th></tr></thead>
            <tbody>
              {record.by_quality.map((q) => (
                <tr key={q.metric}>
                  <th scope="row">{q.metric.split(".")[1].replace(/_atr$/, "").replace(/_/g, " ")}
                    <span className="muted small"> · {q.metric.split(".")[0]}</span></th>
                  {q.buckets.map((b, i) => (
                    <td key={i} className="num"
                        title={`${b.cases} trades; values ${b.range[0]} to ${b.range[1]}; ${b.verdict ?? ""}`}>
                      {pct(b.win_rate)} <span className="muted small">
                        {b.expectancy_r == null ? "" : `${b.expectancy_r > 0 ? "+" : ""}${b.expectancy_r.toFixed(2)}R`}</span>
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      {record?.rules && <p className="muted small">{record.rules}</p>}
    </div>
  );
}
