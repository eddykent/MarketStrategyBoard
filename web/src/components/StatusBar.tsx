import { useState } from "react";
import type { Status } from "../api";
import { StrategyBuilder } from "./StrategyBuilder";
import { Dialog } from "./Dialog";
import { FeedsCard } from "./FeedsCard";
import { ago, countdown, when } from "../format";

interface Props {
  status: Status | null;
  now: number;
  version: string | null;
  onRefresh: () => void;
  onStrategiesChanged: () => void;
}

export function StatusBar({ status, now, version, onRefresh, onStrategiesChanged }: Props) {
  const busy = status?.refreshing ?? false;
  const [feeds, setFeeds] = useState(false);
  return (
    <header className="statusbar">
      <div className="brand">
        <span className="logo" aria-hidden="true">
          <svg viewBox="0 0 32 32" width="22" height="22">
            <path d="M5 23l7-8 6 4 9-11" stroke="currentColor" strokeWidth="3.2" fill="none"
                  strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
        <h1>MarketStrategyBoard</h1>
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
          <dt title="MarketStrategyBoard downloads and rescans just after every candle of the smallest timeframe closes">
            Next scan{status ? ` (every ${status.base_timeframe})` : ""}
          </dt>
          <dd className="mono">{countdown(status?.next_refresh ?? null, now)}</dd>
        </div>
        <div>
          <dt>Instruments</dt>
          <dd>
            {status ? `${status.pairs_loaded}/${status.pairs_total}` : "–"}
            <span className="muted"> · {status?.provider ?? "–"}</span>
          </dd>
        </div>
      </dl>

      <div className="controls">
        <button onClick={() => setFeeds(true)} title="Where the board's data comes from and whether each feed is working">Data feeds</button>
        <Dialog open={feeds} title="Data feeds" onClose={() => setFeeds(false)} wide>
          <FeedsCard version={version} inDialog />
        </Dialog>
        <StrategyBuilder onChanged={onStrategiesChanged}
                         features={(status?.plugins ?? []).flatMap((p) => p.features)} />
        <button className="primary" onClick={onRefresh} disabled={busy}>
          {busy ? "Refreshing…" : "Refresh now"}
        </button>
      </div>

      {status?.news?.error && (
        <p className="banner small" role="status">
          News is off: {status.news.error}. News filters are being ignored (they pass) until Market Mood Board is running.
        </p>
      )}
      {status?.last_error && (
        <p className="banner" role="alert">
          Last download had a problem{status.failed_pairs.length ? ` (${status.failed_pairs.join(", ")})` : ""}:{" "}
          {status.last_error}. Showing the last good data.
        </p>
      )}
    </header>
  );
}
