import { useMemo, useState } from "react";
import type { Signal, Verdict } from "../api";
import { signed, when } from "../format";
import { VERDICT_TONE, passedCount, signalKey } from "../signalInfo";

// --- sorting ---------------------------------------------------------------------

export type SortKey =
  | "time" | "pair" | "timeframe" | "side" | "signal" | "verdict" | "filters" | "atr_pips" | "score";
export interface Sort { key: SortKey; desc: boolean }
export const DEFAULT_SORT: Sort = { key: "time", desc: true };   // newest first

const TF_ORDER: Record<string, number> = { "5m": 0, "10m": 1, "15m": 2, "1h": 3, "4h": 4, D: 5, W: 6 };
const VERDICT_ORDER: Record<Verdict, number> = {
  "filters agree": 3, mixed: 2, "no filters": 1, "filters against": 0,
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
  { key: "score", label: "Score", num: true, title: "% of the signal's filters that passed", firstDesc: true },
];

export interface Forming {
  pattern: string; pair: string; timeframe: string; side: number; level: number | null;
  known_time: string; first_seen: string | null; distance_atr: number;
}

interface Props {
  forming: Forming[];
  showForming: boolean;
  onShowForming: (v: boolean) => void;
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
  selected: string | null;              // signalKey of the chosen signal
  signalIO?: boolean;                   // the Backtest add-on offers export/import of the log
  onSelect: (s: Signal | null) => void;
}

export function SignalList({ forming, showForming, onShowForming, sort, onSort, signals: unsorted, total, bars, onBars, agreeOnly, onAgreeOnly, focus,
                             onClearFocus, selected, onSelect, signalIO }: Props) {
  const [ioMessage, setIoMessage] = useState<string | null>(null);
  const importLog = (file: File) => file.text().then((text) => {
    const body = file.name.toLowerCase().endsWith(".csv") ? { csv: text } : JSON.parse(text);
    return fetch("/api/plugins/backtest/signals/import", { method: "POST", headers: { "Content-Type": "application/json" },
                                                           body: JSON.stringify(body) })
      .then((r) => r.json())
      .then((r) => setIoMessage(r.detail ?? `Imported ${r.imported}, skipped ${r.skipped} already here, ${r.invalid} invalid. ${r.note ?? ""}`));
  }).catch((e: Error) => setIoMessage(`Import failed: ${e.message}`));
  const signals = useMemo(() => sortSignals(unsorted, sort), [unsorted, sort]);
  const clickHeader = (key: SortKey, firstDesc = false) =>
    onSort(sort.key === key ? { key, desc: !sort.desc } : { key, desc: firstDesc });

  return (
    <section className="card signals-card">
      <div className="signals-inner">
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
            All filters pass only
          </label>
          <label className="check" title="Patterns whose shape is known and price is near the line they must close through">
            <input type="checkbox" checked={showForming} onChange={(e) => onShowForming(e.target.checked)} />
            Show forming ({forming.length})
          </label>
          {signalIO && (
            <span className="log-io">
              <a className="link small" href="/api/plugins/backtest/signals/export" download>Export log (JSON)</a>{" · "}
              <a className="link small" href="/api/plugins/backtest/signals/export?format=csv" download>CSV</a>{" · "}
              <label className="link small">Import…<input type="file" accept=".json,.csv" hidden
                onChange={(e) => { const f = e.target.files?.[0]; if (f) importLog(f); e.target.value = ""; }} /></label>
            </span>
          )}
          {focus && (
            <button className="chip" onClick={onClearFocus} title="Clear currency filter">
              {focus} ✕
            </button>
          )}
        </div>
      </div>

      {ioMessage && <p className="muted small" role="status">{ioMessage}</p>}
      <p className="muted small">
        Showing {signals.length} of {total}. Click a column to sort, a row for its reasons and chart.
        {(sort.key !== DEFAULT_SORT.key || sort.desc !== DEFAULT_SORT.desc) && (
          <> <button className="link small" onClick={() => onSort(DEFAULT_SORT)}>Reset to newest first</button></>
        )}
      </p>

      {signals.length === 0 && !(showForming && forming.length) ? (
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
              {showForming && forming.map((f) => (
                <tr key={`f|${f.pattern}|${f.pair}|${f.timeframe}|${f.known_time}`} className="row forming-row"
                    title={`Not a signal yet: confirms if price closes through ${f.level == null ? "one of its lines"
                      : +f.level.toPrecision(6)} (now ${f.distance_atr.toFixed(2)} ATR away)`}>
                  <td>{f.first_seen ? when(f.first_seen) : "now"}</td>
                  <td className="pair">{f.pair.slice(0, 3)}/{f.pair.slice(3)}</td>
                  <td>{f.timeframe}</td>
                  <td>{f.side > 0 ? <span className="side buy">BUY?</span> : f.side < 0 ? <span className="side sell">SELL?</span>
                       : <span className="muted">either</span>}</td>
                  <td>{f.pattern.replace(" (forming)", "")}</td>
                  <td><span className="pill forming">forming</span></td>
                  <td className="num">–</td>
                  <td className="num">{f.distance_atr.toFixed(1)} away</td>
                  <td className="num">–</td>
                </tr>
              ))}
              {signals.map((s) => {
                const k = signalKey(s);
                const isOpen = selected === k;
                return (
                  <tr key={k} className={`row ${isOpen ? "open" : ""}`} onClick={() => onSelect(isOpen ? null : s)}
                      aria-selected={isOpen}>
                    <td>{when(s.close_time)}</td>
                    <td className="pair">{s.pair.slice(0, 3)}/{s.pair.slice(3)}</td>
                    <td>{s.timeframe}</td>
                    <td><span className={`side ${s.side.toLowerCase()}`}>{s.side}</span></td>
                    <td>{s.signal}</td>
                    <td><span className={`pill ${VERDICT_TONE[s.verdict as Verdict]}`}>{s.verdict}</span></td>
                    <td className="num">{(() => { const [p, n] = passedCount(s); return n ? `${p}/${n}` : "–"; })()}</td>
                    <td className="num">{s.atr_pips?.toFixed(1) ?? "–"}</td>
                    <td className="num strong">{signed(s.score)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      </div>
    </section>
  );
}
