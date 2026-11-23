import type { Method, Status } from "../api";
import { StrategyBuilder } from "./StrategyBuilder";
import { ago, countdown, when } from "../format";

interface Props {
  status: Status | null;
  now: number;
  method: Method;
  onMethod: (m: Method) => void;
  onRefresh: () => void;
  onStrategiesChanged: () => void;
}

export function StatusBar({ status, now, method, onMethod, onRefresh, onStrategiesChanged }: Props) {
  const busy = status?.refreshing ?? false;
  return (
    <header className="statusbar">
      <div className="brand">
        <span className="logo" aria-hidden="true">
          <svg viewBox="0 0 32 32" width="22" height="22">
            <path d="M5 23l7-8 6 4 9-11" stroke="currentColor" strokeWidth="3.2" fill="none"
                  strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
        <h1>ForexStrategyBoard</h1>
      </div>

      <dl className="facts">
        <div>
          <dt>Data up to</dt>
          <dd>{when(status?.data_until ?? null)}</dd>
        </div>
        <div>
          <dt>Last refresh</dt>
          <dd>{busy ? <span className="pulse">refreshing…</span> : ago(status?.last_refresh ?? null, now)}</dd>
        </div>
        <div>
          <dt title="ForexStrategyBoard downloads and rescans just after every candle of the smallest timeframe closes">
            Next scan{status ? ` (every ${status.base_timeframe})` : ""}
          </dt>
          <dd className="mono">{countdown(status?.next_refresh ?? null, now)}</dd>
        </div>
        <div>
          <dt>Pairs</dt>
          <dd>
            {status ? `${status.pairs_loaded}/${status.pairs_total}` : "–"}
            <span className="muted"> · {status?.provider ?? "–"}</span>
          </dd>
        </div>
      </dl>

      <div className="controls">
        <div className="segmented" role="group" aria-label="Strength method">
          {(["rsi", "stoch"] as Method[]).map((m) => (
            <button key={m} aria-pressed={method === m} onClick={() => onMethod(m)}>
              {m === "rsi" ? "RSI" : "Stochastic"}
            </button>
          ))}
        </div>
        <StrategyBuilder onChanged={onStrategiesChanged} />
        <button className="primary" onClick={onRefresh} disabled={busy}>
          {busy ? "Refreshing…" : "Refresh now"}
        </button>
      </div>

      {status?.last_error && (
        <p className="banner" role="alert">
          Last download had a problem{status.failed_pairs.length ? ` (${status.failed_pairs.join(", ")})` : ""}:{" "}
          {status.last_error}. Showing the last good data.
        </p>
      )}
    </header>
  );
}
