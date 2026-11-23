import { Fragment, useMemo, useState } from "react";
import type { Component, Signal, Verdict } from "../api";
import { signed, when } from "../format";
import { SignalChart } from "./SignalChart";
import { TrackRecord } from "./TrackRecord";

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

// --- filters -----------------------------------------------------------------------
// Everything a signal was checked against, in one list. Currency strength is just one kind of
// filter, so nothing here is specific to forex (ready for stocks later).

function filtersOf(s: Signal): Component[] {
  return s.components.filter((c) => c.kind === "filter");
}

function filterLabel(c: Component, pair: string): string {
  if (c.name === "currency strength") {
    return `Currency strength agrees (${pair.slice(0, 3)} vs ${pair.slice(3)})`;
  }
  return c.condition ?? c.name ?? "filter";
}

function filterValue(c: Component): string {
  if (c.name === "currency strength") return c.value == null ? "no data" : `gap ${signed(c.value, 1)}`;
  if (c.left == null) return "no data";
  const fmt = (v: number) => (Math.abs(v) >= 1000 || Math.abs(v) < 0.01 ? v.toPrecision(5) : String(+v.toFixed(5)));
  return c.right == null ? fmt(c.left) : `${fmt(c.left)} vs ${fmt(c.right)}`;
}

function passedCount(s: Signal): [number, number] {
  const f = filtersOf(s);
  return [f.filter((c) => c.passed).length, f.length];
}

// --- sorting ---------------------------------------------------------------------

export type SortKey =
  | "time" | "pair" | "timeframe" | "side" | "signal" | "verdict" | "filters" | "atr_pips" | "score";
export interface Sort { key: SortKey; desc: boolean }
export const DEFAULT_SORT: Sort = { key: "time", desc: true };   // newest first

const TF_ORDER: Record<string, number> = { "5m": 0, "10m": 1, "15m": 2, "1h": 3, "4h": 4, D: 5, W: 6 };
const VERDICT_ORDER: Record<Verdict, number> = {
  "trend agrees": 5, "pullback in trend": 4, mixed: 3, "no higher tf": 2, "against trend": 1, "counter-trend": 0,
};

function sortValue(s: Signal, key: SortKey): number | string | null {
  switch (key) {
    case "time": return Date.parse(s.close_time);   // when it could first be seen
    case "timeframe": return TF_ORDER[s.timeframe] ?? 99;
    case "verdict": return VERDICT_ORDER[s.verdict];
    case "side": return s.direction;
    case "filters": { const [p, n] = passedCount(s); return n ? p / n + p * 1e-3 : null; }
    default: return s[key];
  }
}

export function sortSignals(list: Signal[], sort: Sort): Signal[] {
  const dir = sort.desc ? -1 : 1;
  return [...list].sort((a, b) => {
    const x = sortValue(a, sort.key), y = sortValue(b, sort.key);
    if (x === null && y === null) return 0;
    if (x === null) return 1; // blanks always last
    if (y === null) return -1;
    const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
    return c !== 0 ? c * dir : Date.parse(b.close_time) - Date.parse(a.close_time); // ties: newest first
  });
}

const COLUMNS: { key: SortKey; label: string; num?: boolean; title?: string; firstDesc?: boolean }[] = [
  { key: "time", label: "Closed", firstDesc: true, title: "When the signal's candle closed: the first moment it could be seen" },
  { key: "pair", label: "Pair" },
  { key: "timeframe", label: "TF" },
  { key: "side", label: "Side" },
  { key: "signal", label: "Signal" },
  { key: "verdict", label: "Verdict", firstDesc: true },
  { key: "filters", label: "Filters", num: true, title: "How many of the signal's filters passed", firstDesc: true },
  { key: "atr_pips", label: "ATR (pips)", num: true, firstDesc: true },
  { key: "score", label: "Score", num: true, title: "How strongly currency strength backs the signal", firstDesc: true },
];

interface Props {
  sort: Sort;
  onSort: (s: Sort) => void;
  signals: Signal[];
  total: number;
  bars: number;
  onBars: (n: number) => void;
  agreeOnly: boolean;
  onAgreeOnly: (v: boolean) => void;
  focus: string | null;
  onClearFocus: () => void;
  timeframes: string[];
  method: string;
}

const key = (s: Signal) => `${s.strategy}|${s.time}|${s.pair}|${s.timeframe}|${s.signal}`;

export function SignalList({ sort, onSort, signals: unsorted, total, bars, onBars, agreeOnly, onAgreeOnly, focus,
                             onClearFocus, timeframes, method }: Props) {
  const [open, setOpen] = useState<string | null>(null);
  const signals = useMemo(() => sortSignals(unsorted, sort), [unsorted, sort]);
  const clickHeader = (key: SortKey, firstDesc = false) =>
    onSort(sort.key === key ? { key, desc: !sort.desc } : { key, desc: firstDesc });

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
        Showing {signals.length} of {total}. Click a column to sort, a row for the reasons and its chart.
        {(sort.key !== DEFAULT_SORT.key || sort.desc !== DEFAULT_SORT.desc) && (
          <> <button className="link small" onClick={() => onSort(DEFAULT_SORT)}>Reset to newest first</button></>
        )}
      </p>

      {signals.length === 0 ? (
        <p className="empty">No signals match. Try more candles or turn off the filters.</p>
      ) : (
        <div className="table-wrap">
          <table className="signals">
            <thead>
              <tr>
                {COLUMNS.map((c) => {
                  const active = sort.key === c.key;
                  return (
                    <th key={c.key} scope="col" className={c.num ? "num" : undefined} title={c.title}
                        aria-sort={active ? (sort.desc ? "descending" : "ascending") : "none"}>
                      <button className={`sort ${active ? "active" : ""}`} onClick={() => clickHeader(c.key, c.firstDesc)}>
                        {c.label}
                        <span className="arrow" aria-hidden="true">{active ? (sort.desc ? "▼" : "▲") : "↕"}</span>
                      </button>
                    </th>
                  );
                })}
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
                      <td>{when(s.close_time)}</td>
                      <td className="pair">{s.pair.slice(0, 3)}/{s.pair.slice(3)}</td>
                      <td>{s.timeframe}</td>
                      <td><span className={`side ${s.side.toLowerCase()}`}>{s.side}</span></td>
                      <td>{s.signal}</td>
                      <td><span className={`pill ${VERDICT_TONE[s.verdict]}`}>{s.verdict}</span></td>
                      <td className="num">{(() => { const [p, n] = passedCount(s); return n ? `${p}/${n}` : "–"; })()}</td>
                      <td className="num">{s.atr_pips?.toFixed(1) ?? "–"}</td>
                      <td className="num strong">{signed(s.score)}</td>
                    </tr>
                    {isOpen && (
                      <tr className="detail">
                        <td colSpan={COLUMNS.length}>
                          <div className="why">
                            <div>
                              <h3>What happened</h3>
                              <p>{s.detail} on the {s.timeframe} candle that closed {when(s.close_time)}.</p>
                              <p className="muted">
                                {s.style === "momentum"
                                  ? "Momentum signal: expects the move to continue."
                                  : "Reversal signal: expects price to turn."}{" "}
                                Strategy: <strong>{s.strategy}</strong>.
                              </p>
                            </div>
                            <div>
                              <h3>Filters</h3>
                              {filtersOf(s).length === 0 ? (
                                <p className="muted">This strategy has no filters.</p>
                              ) : (
                                <ul className="filters-list">
                                  {filtersOf(s).map((c, i) => (
                                    <li key={i} className={c.passed ? "pass" : "fail"}>
                                      <span className="mark" aria-label={c.passed ? "passed" : "blocked"}>
                                        {c.passed ? "✓" : "✗"}
                                      </span>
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
                                Close {s.close ?? "–"}. One ATR is about <strong>{s.atr_pips?.toFixed(1) ?? "–"} pips</strong>,
                                a typical candle's range on {s.timeframe}. A guide for stop distance.
                              </p>
                              <p className="muted">Score {signed(s.score, 1)}</p>
                            </div>
                            <TrackRecord signal={s} />
                          </div>
                          <SignalChart signal={s} timeframes={timeframes} method={method} />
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
