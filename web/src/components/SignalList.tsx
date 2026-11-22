import { Fragment, useState } from "react";
import type { Signal, Verdict } from "../api";
import { signed, when } from "../format";

const VERDICT_TONE: Record<Verdict, "good" | "neutral" | "warn"> = {
  "trend agrees": "good",
  "pullback in trend": "good",
  mixed: "neutral",
  "no higher tf": "neutral",
  "against trend": "warn",
  "counter-trend": "warn",
};

const VERDICT_WHY: Record<Verdict, string> = {
  "trend agrees":
    "A momentum signal, and currency strength points the same way on this timeframe and the next one up.",
  "pullback in trend":
    "A reversal signal against the short-term move, but the higher timeframe's strength backs it: a dip within a trend.",
  mixed: "Currency strength agrees on one timeframe but not the other.",
  "no higher tf": "A weekly signal: there's no higher timeframe to check it against.",
  "against trend": "A momentum signal while currency strength points the other way on both timeframes.",
  "counter-trend":
    "A reversal signal with the higher timeframe also against it: trying to catch a turn against the trend.",
};

interface Props {
  signals: Signal[];
  total: number;
  bars: number;
  onBars: (n: number) => void;
  agreeOnly: boolean;
  onAgreeOnly: (v: boolean) => void;
  focus: string | null;
  onClearFocus: () => void;
}

const key = (s: Signal) => `${s.time}|${s.pair}|${s.timeframe}|${s.signal}`;

export function SignalList({ signals, total, bars, onBars, agreeOnly, onAgreeOnly, focus, onClearFocus }: Props) {
  const [open, setOpen] = useState<string | null>(null);

  return (
    <section className="card">
      <div className="card-head">
        <h2>Signals</h2>
        <div className="filters">
          <label>
            Last
            <select value={bars} onChange={(e) => onBars(Number(e.target.value))}>
              {[1, 2, 4, 8, 16].map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
            completed candle{bars > 1 ? "s" : ""}
          </label>
          <label className="check">
            <input type="checkbox" checked={agreeOnly} onChange={(e) => onAgreeOnly(e.target.checked)} />
            Backed by strength only
          </label>
          {focus && (
            <button className="chip" onClick={onClearFocus} title="Clear currency filter">
              {focus} ✕
            </button>
          )}
        </div>
      </div>

      <p className="muted small">
        Showing {signals.length} of {total}. Best backed by currency strength first. Click a row for the reasons.
      </p>

      {signals.length === 0 ? (
        <p className="empty">No signals match. Try more candles or turn off the filters.</p>
      ) : (
        <div className="table-wrap">
          <table className="signals">
            <thead>
              <tr>
                <th scope="col">Candle</th>
                <th scope="col">Pair</th>
                <th scope="col">TF</th>
                <th scope="col">Side</th>
                <th scope="col">Signal</th>
                <th scope="col">Verdict</th>
                <th scope="col" className="num" title="Base minus quote strength, signal timeframe">Gap</th>
                <th scope="col" className="num" title="Same, next timeframe up">HTF gap</th>
                <th scope="col" className="num">ATR (pips)</th>
              </tr>
            </thead>
            <tbody>
              {signals.map((s) => {
                const k = key(s);
                const isOpen = open === k;
                return (
                  <Fragment key={k}>
                    <tr className={`row ${isOpen ? "open" : ""}`} onClick={() => setOpen(isOpen ? null : k)}
                        aria-expanded={isOpen}>
                      <td>{when(s.time)}</td>
                      <td className="pair">{s.pair.slice(0, 3)}/{s.pair.slice(3)}</td>
                      <td>{s.timeframe}</td>
                      <td><span className={`side ${s.side.toLowerCase()}`}>{s.side}</span></td>
                      <td>{s.signal}</td>
                      <td><span className={`pill ${VERDICT_TONE[s.verdict]}`}>{s.verdict}</span></td>
                      <td className="num">{signed(s.gap)}</td>
                      <td className="num">{signed(s.gap_htf)}</td>
                      <td className="num">{s.atr_pips?.toFixed(1) ?? "–"}</td>
                    </tr>
                    {isOpen && (
                      <tr className="detail">
                        <td colSpan={9}>
                          <div className="why">
                            <div>
                              <h3>What happened</h3>
                              <p>{s.detail} on the {s.timeframe} candle that closed {when(s.close_time)}.</p>
                              <p className="muted">
                                {s.style === "momentum"
                                  ? "Momentum signal: expects the move to continue."
                                  : "Reversal signal: expects price to turn."}
                              </p>
                            </div>
                            <div>
                              <h3>Currency strength</h3>
                              <p>{VERDICT_WHY[s.verdict]}</p>
                              <p className="muted">
                                {s.pair.slice(0, 3)} minus {s.pair.slice(3)}: {signed(s.gap, 1)} on {s.timeframe},{" "}
                                {s.gap_htf === null ? "no higher timeframe" : `${signed(s.gap_htf, 1)} on the next timeframe up`}.
                              </p>
                            </div>
                            <div>
                              <h3>Size it up</h3>
                              <p>
                                Close {s.close ?? "–"}. One ATR is about <strong>{s.atr_pips?.toFixed(1) ?? "–"} pips</strong>,
                                a typical candle's range on {s.timeframe}. A guide for stop distance.
                              </p>
                              <p className="muted">Score {signed(s.score, 1)}</p>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
