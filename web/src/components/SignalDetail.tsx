import type { Signal } from "../api";
import { signed, when } from "../format";
import { VERDICT_WHY, filterLabel, filterValue, filtersOf } from "../signalInfo";
import { SignalChart } from "./SignalChart";
import { TrackRecord } from "./TrackRecord";

interface Props {
  signal: Signal;
  timeframes: string[];
  method: string;
  onClose: () => void;
}

/** The chosen signal, full width: what happened, its filters, sizing, track record and chart. */
export function SignalDetail({ signal: s, timeframes, method, onClose }: Props) {
  const filters = filtersOf(s);
  return (
    <section className="card wide signal-detail" aria-label="Selected signal">
      <div className="card-head">
        <h2>
          <span className={`side ${s.side.toLowerCase()}`}>{s.side}</span> {s.pair.slice(0, 3)}/{s.pair.slice(3)}{" "}
          {s.timeframe} · {s.signal}
        </h2>
        <button className="link" onClick={onClose} aria-label="Close the selected signal">Close ✕</button>
      </div>
      <div className="why">
        <div>
          <h3>What happened</h3>
          <p>{s.detail} on the {s.timeframe} candle that closed {when(s.close_time)}.</p>
          <p className="muted">
            {s.style === "momentum" ? "Momentum signal: expects the move to continue."
                                    : "Reversal signal: expects price to turn."}{" "}
            Strategy: <strong>{s.strategy}</strong>.
          </p>
        </div>
        <div>
          <h3>Filters</h3>
          {filters.length === 0 ? (
            <p className="muted">This strategy has no filters.</p>
          ) : (
            <ul className="filters-list">
              {filters.map((c, i) => (
                <li key={i} className={c.passed ? "pass" : "fail"}>
                  <span className="mark" aria-label={c.passed ? "passed" : "blocked"}>{c.passed ? "✓" : "✗"}</span>
                  <span>{filterLabel(c, s.pair)} <span className="muted">[{c.timeframe}]</span></span>
                  <span className="muted mono">{filterValue(c)}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="muted">Verdict: {VERDICT_WHY[s.verdict]}</p>
        </div>
        <div>
          <h3>Size it up</h3>
          <p>
            Close {s.close ?? "–"}. One ATR is about <strong>{s.atr_pips?.toFixed(1) ?? "–"} pips</strong>, a typical
            candle's range on {s.timeframe}. A guide for stop distance.
          </p>
          <p className="muted">Score {signed(s.score, 1)}</p>
        </div>
        <TrackRecord signal={s} />
      </div>
      <SignalChart signal={s} timeframes={timeframes} method={method} />
    </section>
  );
}
