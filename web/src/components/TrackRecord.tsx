import { useEffect, useState } from "react";
import { api, type Signal, type StrategyStats, type TrackRecordResult } from "../api";

/**
 * The track record box in a signal's reasons.
 * Free app: a locked teaser with how many live signals have been logged (that much is free).
 * With the ForexStrategyBoard Backtest add-on installed: whatever the add-on reports.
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

  const where = `${signal.pair.slice(0, 3)}/${signal.pair.slice(3)} ${signal.timeframe}`;
  return (
    <div>
      <h3>Track record</h3>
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
          <strong>ForexStrategyBoard Backtest</strong> (add-on).
        </p>
      )}
      {record && <p>{record.summary}</p>}
    </div>
  );
}
