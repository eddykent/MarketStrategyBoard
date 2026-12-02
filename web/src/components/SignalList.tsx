import { useMemo, useState, type ReactNode } from "react";
import type { Signal, Verdict } from "../api";
import { when } from "../format";
import { Dialog } from "./Dialog";
import { VERDICT_TONE, passedCount, signalKey } from "../signalInfo";
import { label } from "../instruments";

// --- sorting ---------------------------------------------------------------------

export type SortKey =
  | "time" | "pair" | "timeframe" | "side" | "signal" | "verdict" | "filters" | "atr_pips" | "score" | "stop" | "target";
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
    case "stop": return s.plan?.stop ?? null;
    case "target": return s.plan?.target ?? null;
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
  { key: "pair", label: "Instrument" },
  { key: "timeframe", label: "TF" },
  { key: "side", label: "Side" },
  { key: "signal", label: "Signal" },
  // Verdict, ATR and Score taken off (Edward, 2026-11-25): Filters says the same as Verdict, and the other two
  // weren't clear. They're still in the signal's own pop-up.
  { key: "filters", label: "Filters", num: true, title: "How many of the signal's filters passed", firstDesc: true },
  { key: "stop", label: "Stop loss", num: true, title: "The strategy's stop-loss price for this signal (from its exits)" },
  { key: "target", label: "Take profit", num: true, title: "The strategy's take-profit price for this signal (from its exits)" },
];

/** Prices to 6 significant digits (1.08423, 157.234). */
const price = (v: number | null | undefined) => (v == null ? "–" : String(+v.toPrecision(6)));

/** Export the signal log: format, and how many / how far back (Backtest add-on). */
function ExportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [format, setFormat] = useState<"json" | "csv">("json");
  const [mode, setMode] = useState<"all" | "days" | "limit">("days");
  const [days, setDays] = useState(30);
  const [limit, setLimit] = useState(500);
  const q = new URLSearchParams({ format, ...(mode === "days" ? { days: String(days) } : mode === "limit" ? { limit: String(limit) } : {}) });
  return (
    <Dialog open={open} title="Export signals" onClose={onClose}>
      <div className="form-grid">
        <span>Format</span>
        <div className="segmented">
          {(["json", "csv"] as const).map((f) => <button key={f} aria-pressed={format === f} onClick={() => setFormat(f)}>{f.toUpperCase()}</button>)}
        </div>
        <span>Which signals</span>
        <div className="stack-sm">
          <label className="check"><input type="radio" checked={mode === "days"} onChange={() => setMode("days")} /> the last{" "}
            <input type="number" min={1} max={3650} value={days} onChange={(e) => setDays(Number(e.target.value))} className="num-input" /> days</label>
          <label className="check"><input type="radio" checked={mode === "limit"} onChange={() => setMode("limit")} /> the newest{" "}
            <input type="number" min={1} max={1000000} step={100} value={limit} onChange={(e) => setLimit(Number(e.target.value))} className="num-input" /> signals</label>
          <label className="check"><input type="radio" checked={mode === "all"} onChange={() => setMode("all")} /> everything in the log</label>
        </div>
      </div>
      <div className="row-end">
        <a className="small-btn primary" href={`/api/plugins/backtest/signals/export?${q}`} download onClick={() => window.setTimeout(onClose, 300)}>
          Download</a>
      </div>
    </Dialog>
  );
}

/** Import signals from a JSON or CSV export, under a strategy name (Backtest add-on). */
function ImportDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (msg: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const go = () => {
    if (!file) return;
    setBusy(true);
    file.text().then((text) => {
      const body = file.name.toLowerCase().endsWith(".csv") ? { csv: text } : JSON.parse(text);
      return fetch("/api/plugins/backtest/signals/import", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...body, ...(name.trim() ? { strategy: name.trim() } : {}) }) }).then((r) => r.json());
    }).then((r) => { onDone(r.detail ?? `Imported ${r.imported}, skipped ${r.skipped} already here, ${r.invalid} invalid. ${r.note ?? ""}`); onClose(); })
      .catch((e: Error) => onDone(`Import failed: ${e.message}`)).finally(() => setBusy(false));
  };
  return (
    <Dialog open={open} title="Import signals" onClose={onClose}>
      <div className="form-grid">
        <span>File</span>
        <input type="file" accept=".json,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <span>Strategy name</span>
        <label><input value={name} onChange={(e) => setName(e.target.value)} placeholder="keep the names in the file" />
          <span className="muted small"> e.g. "Friend's RSI strategy": every imported signal is filed under it</span></label>
      </div>
      <p className="muted small">Imported signals are kept apart from this computer's own live record (source = imported).</p>
      <div className="row-end">
        <button className="small-btn primary" onClick={go} disabled={!file || busy}>{busy ? "Importing…" : "Import"}</button>
      </div>
    </Dialog>
  );
}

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
  history?: ReactNode;                  // the signal history, as the second tab
}

export function SignalList({ forming, showForming, onShowForming, sort, onSort, signals: unsorted, total, bars, onBars, agreeOnly, onAgreeOnly, focus,
                             onClearFocus, selected, onSelect, signalIO, history }: Props) {
  const [ioMessage, setIoMessage] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"export" | "import" | null>(null);
  const [tab, setTab] = useState<"now" | "history">("now");
  const signals = useMemo(() => sortSignals(unsorted, sort), [unsorted, sort]);
  const clickHeader = (key: SortKey, firstDesc = false) =>
    onSort(sort.key === key ? { key, desc: !sort.desc } : { key, desc: firstDesc });

  return (
    <section className="card signals-card">
      <div className="signals-inner">
      <div className="card-head">
        <h2>Signals</h2>
        <div className="tabs inline" role="tablist">
          <button role="tab" aria-selected={tab === "now"} onClick={() => setTab("now")}>Latest</button>
          <button role="tab" aria-selected={tab === "history"} onClick={() => setTab("history")}>History</button>
        </div>
        {signalIO && (
          <span className="row-end">
            <button className="small-btn" onClick={() => setDialog("export")}>Export</button>
            <button className="small-btn" onClick={() => setDialog("import")}>Import</button>
          </span>
        )}
      </div>
      <ExportDialog open={dialog === "export"} onClose={() => setDialog(null)} />
      <ImportDialog open={dialog === "import"} onClose={() => setDialog(null)} onDone={setIoMessage} />
      {ioMessage && <p className="muted small" role="status">{ioMessage}</p>}
      {tab === "history" ? history : <>
      <div className="card-head sub">
        <div className="filters">
          <label title={"A candle is complete once its time is up (a 1h candle at the top of the hour). Signals only come from "
                        + "completed candles, so they never change afterwards. Last 1 = signals from the newest completed candle "
                        + "of each timeframe; Last 4 = from any of the newest four."}>
            Last
            <select value={bars} onChange={(e) => onBars(Number(e.target.value))}>
              {[1, 2, 4, 8, 16].map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
            completed candle{bars > 1 ? "s" : ""} <span className="help" aria-hidden="true">ⓘ</span>
          </label>
          <label className="check">
            <input type="checkbox" checked={agreeOnly} onChange={(e) => onAgreeOnly(e.target.checked)} />
            All filters pass only
          </label>
          <label className="check" title="Patterns whose shape is known and price is near the line they must close through">
            <input type="checkbox" checked={showForming} onChange={(e) => onShowForming(e.target.checked)} />
            Show forming ({forming.length})
          </label>
          {focus && (
            <button className="chip" onClick={onClearFocus} title="Clear currency filter">
              {focus} ✕
            </button>
          )}
        </div>
      </div>

      <p className="muted small">
        Showing {signals.length} of {total}{showForming && forming.length ? `, plus ${forming.length} forming` : ""}.
        {" "}Click a column to sort, a row for its reasons and chart.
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
              {showForming && forming.length > 0 && (
                <tr className="group-row"><td colSpan={COLUMNS.length}>
                  Forming patterns ({forming.length}), nearest to confirming first: not signals yet</td></tr>)}
              {showForming && forming.map((f) => (
                <tr key={`f|${f.pattern}|${f.pair}|${f.timeframe}|${f.known_time}`} className="row forming-row"
                    title={`Not a signal yet: confirms if price closes through ${f.level == null ? "one of its lines"
                      : +f.level.toPrecision(6)} (now ${f.distance_atr.toFixed(2)} ATR away)`}>
                  <td>{f.first_seen ? when(f.first_seen) : "now"}</td>
                  <td className="pair">{label(f.pair)}</td>
                  <td>{f.timeframe}</td>
                  <td>{f.side > 0 ? <span className="side buy">BUY?</span> : f.side < 0 ? <span className="side sell">SELL?</span>
                       : <span className="muted">either</span>}</td>
                  <td>{f.pattern.replace(" (forming)", "")} <span className="pill forming">forming</span></td>
                  <td className="num">–</td>
                  <td className="num" colSpan={2} title={`Price is ${f.distance_atr.toFixed(1)} ATR from the line it must close through to confirm`}>
                    {f.distance_atr.toFixed(1)} ATR to confirm</td>
                </tr>
              ))}
              {showForming && forming.length > 0 && signals.length > 0 && (
                <tr className="group-row"><td colSpan={COLUMNS.length}>Signals ({signals.length})</td></tr>)}
              {signals.map((s) => {
                const k = signalKey(s);
                const isOpen = selected === k;
                return (
                  <tr key={k} className={`row ${isOpen ? "open" : ""}`} onClick={() => onSelect(isOpen ? null : s)}
                      aria-selected={isOpen}>
                    <td>{when(s.close_time)}</td>
                    <td className="pair">{label(s.pair)}</td>
                    <td>{s.timeframe}</td>
                    <td><span className={`side ${s.side.toLowerCase()}`}>{s.side}</span></td>
                    <td>{s.signal}</td>
                    <td className="num">{(() => {
                      const [p, n] = passedCount(s);
                      return n ? <span className={`pill ${VERDICT_TONE[s.verdict as Verdict]}`} title={s.verdict}>{p}/{n}</span> : "–";
                    })()}</td>
                    <td className="num mono">{price(s.plan?.stop)}</td>
                    <td className="num mono">{price(s.plan?.target)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      </>}
      </div>
    </section>
  );
}
