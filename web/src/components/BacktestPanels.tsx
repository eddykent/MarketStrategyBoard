import { useEffect, useRef, useState } from "react";
import { api, type StrategyFile } from "../api";
import { MetricGroups, OverTimeCharts, type Metrics, type OverTime } from "./BacktestMetrics";
import { RowsTable, type Column } from "./RowsTable";
import { loadSelection, selectionBody, SelectionEditor, type Selection } from "./SelectionEditor";

// The paid add-on's backtest and strategy finder. The free app only displays what the add-on returns.

const r2 = (v: number | null | undefined, unit = "R") =>
  v == null ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(2)}${unit}`;
const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);

// a finished finder run saved on disk (2026-12-09), one line of the past-runs list
type SavedRun = { id: string; finished_at: string | null; size_kb: number; algorithm?: string; tried?: number | null;
  combinations?: number | null; finds: number; stopped_early?: boolean; walk_forward?: boolean; cost_check?: boolean;
  top?: { name: string; test_r: number | null } | null };
const fmtWhen = (iso: string | null | undefined) =>      // the board's local time, e.g. "8 Dec, 06:15"
  iso ? new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
const runLabel = (r: SavedRun) => [
  fmtWhen(r.finished_at),
  r.algorithm && r.algorithm !== "random" ? r.algorithm : null,
  r.tried != null ? `${r.tried.toLocaleString()} tried${r.stopped_early ? " (stopped early)" : ""}` : null,
  `${r.finds} find${r.finds === 1 ? "" : "s"}`,
  r.walk_forward ? "walk-forward" : null,
  r.cost_check ? "cost check" : null,
  r.top ? `best: ${r.top.name} (test ${r2(r.top.test_r)})` : null,
].filter(Boolean).join(" · ");

interface Backtest {
  trades: number; summary?: string; win_rate?: number; expectancy_r?: number; total_r?: number;
  profit_factor?: number | null; max_drawdown_r?: number; longest_losing_streak?: number; start?: string; end?: string;
  money?: { start: number; end: number; risk_percent: number; max_drawdown_pct: number };
  equity?: { time: string[]; r: number[]; money: number[]; drawdown_r: number[] };
  monthly?: OverTime["monthly"]; rolling?: OverTime["rolling"]; metrics?: Metrics;
  by_timeframe?: { key: string; trades: number; total_r: number; win_rate: number }[];
  limitations?: string; stop_mode?: string; stop_mode_label?: string; trades_list?: Trade[]; trades_listed_of?: number;
  instruments?: string[]; timeframes?: string[];
  scope?: "found" | "everywhere"; own_scope?: { pairs: string[] | null; timeframes: string[] | null };
  found?: { stop_mode?: string; on?: string } | null; phases?: Phase[]; grid?: Grid;
}
/** A find's results split by the dates it was found with (Kept #81), next to what the finder said. */
interface PhaseStats { trades: number; expectancy_r: number | null; win_rate: number | null }
interface Phase extends PhaseStats { phase: string; label: string; from: string | null; to: string | null; total_r: number;
  finder: PhaseStats | null }
type Trade = Record<string, unknown> & { time: string; pair: string; timeframe: string; signal: string; side: string;
  entry: number | null; stop: number | null; target: number | null; outcome: string; exit?: string; held: number | null; r: number | null };

/** Colour for a headline number that looks bad (Edward, 2026-11-25): red = losing, amber = worth a second look. */
function tone(key: string, v: number | null | undefined, d?: Backtest): "bad" | "meh" | "" {
  if (v == null || !Number.isFinite(v)) return "";
  switch (key) {
    case "expectancy_r": case "total_r": return v < 0 ? "bad" : "";
    case "profit_factor": return v < 1 ? "bad" : v < 1.2 ? "meh" : "";
    case "win_rate": return d?.expectancy_r != null && d.expectancy_r < 0 ? "bad" : "";
    case "max_drawdown_r": return v > 30 ? "bad" : v > 15 ? "meh" : "";
    case "longest_losing_streak": return v >= 15 ? "bad" : v >= 8 ? "meh" : "";
    case "money": return v < 0 ? "bad" : "";
    default: return "";
  }
}

interface StopMode { mode: string; label: string }
/** The stop modes the add-on knows (fetched once). */
export function useStopModes(): StopMode[] {
  const [modes, setModes] = useState<StopMode[]>([]);
  useEffect(() => {
    fetch("/api/plugins/backtest/stop-mode-list").then((r) => r.json()).then((d) => setModes(d.modes ?? [])).catch(() => {});
  }, []);
  return modes;
}

const TRADE_COLS: Column<Trade>[] = [
  { key: "time", label: "Time (UTC)", render: (t) => t.time.slice(0, 16).replace("T", " ") },
  { key: "pair", label: "Instrument" }, { key: "timeframe", label: "TF" },
  { key: "side", label: "Side", render: (t) => <span className={t.side === "BUY" ? "buy-text" : "sell-text"}>{t.side}</span> },
  { key: "signal", label: "Signal" },
  { key: "entry", label: "Entry", num: true }, { key: "stop", label: "Stop", num: true }, { key: "target", label: "Target", num: true },
  { key: "exit", label: "Exit", title: "How the trade ended: take profit, stop loss, the strategy's exit signal, or the 50-candle time limit",
    render: (t) => <span className={`exit-kind exit-${(t.exit ?? "").split(" ")[0]}`}>{t.exit || t.outcome}</span> },
  { key: "held", label: "Held", num: true,
    title: "Candles held: how many candles of the trade's own timeframe passed from entry to exit (a 1h trade held 5 = about 5 hours)",
    render: (t) => (t.held == null ? "–" : `${t.held} candle${t.held === 1 ? "" : "s"}`) },
  { key: "r", label: "R", num: true, title: "Result in multiples of the risk (the stop distance), after the spread",
    render: (t) => <span className={(t.r ?? 0) > 0 ? "good-text" : (t.r ?? 0) < 0 ? "bad-text" : ""}>{r2(t.r, "")}</span> },
];

// --- near-duplicates dropped before the search (Kept #95) --------------------------------------------------------
interface DropRow { dropped: string; kept: string; similarity: number }
interface Deduped { threshold: number; triggers: DropRow[]; filters: DropRow[]; triggers_before: number; filters_before: number }

function DedupeReport({ d }: { d: Deduped }) {
  const [open, setOpen] = useState(false);
  const rows = [...d.triggers.map((x) => ({ ...x, kind: "Trigger" })), ...d.filters.map((x) => ({ ...x, kind: "Filter" }))];
  return (
    <div className="dedupe small">
      <button className="link fold small" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "▾" : "▸"} Dropped {d.triggers.length} of {d.triggers_before} triggers and {d.filters.length} of {d.filters_before} filters
        as {Math.round(d.threshold * 100)}%+ alike an earlier one (measured on the design data)</button>
      {open && (
        <table className="track-record">
          <thead><tr><th>Kind</th><th>Dropped</th><th>Same as</th><th className="num">Alike</th></tr></thead>
          <tbody>{rows.map((x) => (
            <tr key={x.kind + x.dropped}><td>{x.kind}</td><td>{x.dropped}</td><td>{x.kept}</td>
              <td className="num">{Math.round(x.similarity * 100)}%</td></tr>))}</tbody>
        </table>)}
    </div>
  );
}

// --- memory and CPU while the finder runs (Kept #76) -------------------------------------------------------------
/** A search's own settings, as the finder normalised them (Kept #238). Sets are a name, or a list when custom. */
interface RunOptions {
  risk?: string; stops?: number[]; targets?: number[]; timeframes?: string[] | null; min_trades?: number;
  max_drawdown_r?: number | null; window_days?: number | null; max_triggers?: number; max_filters?: number;
  exit_signals?: "off" | "with" | "both"; exit_set?: string | unknown[]; trigger_set?: string | unknown[];
  filter_set?: string | unknown[]; stop_mode?: string; max_combinations?: number | null; workers?: number;
  reuse_history?: boolean; similarity?: number; walk_forward?: boolean; wf_design_days?: number; wf_test_days?: number;
  cost_check?: boolean; min_stop_atr?: Record<string, number>; algorithm?: string; rank_by?: string;
  population?: number; patience?: number; pairs?: string[] | null; top?: number;
}

interface Resources { memory_mb: number; peak_mb: number; processes: number; cpu_pct: number | null; cpus: number | null;
  free_mb?: number; total_mb?: number }
const LOW_FREE_MB = 2048;        // under 2 GB free: say so (fewer workers or instruments use less)

function ResourceLine({ r }: { r: Resources }) {
  const low = r.free_mb != null && r.free_mb < LOW_FREE_MB;
  return (
    <p className={"small " + (low ? "bad-text" : "muted")} title="Memory: what the search and its workers hold now (and the most so far). CPU: share of the whole machine.">
      Memory {r.memory_mb.toLocaleString()} MB (peak {r.peak_mb.toLocaleString()}) across {r.processes} process{r.processes === 1 ? "" : "es"}
      {r.cpu_pct != null ? ` · CPU ${Math.round(r.cpu_pct)}% of ${r.cpus} cores` : ""}
      {r.free_mb != null ? ` · ${(r.free_mb / 1024).toFixed(1)} GB free of ${((r.total_mb ?? 0) / 1024).toFixed(0)} GB` : ""}
      {low ? ". Running low: fewer workers or instruments would use less." : ""}
    </p>
  );
}

// --- heat maps by instrument x timeframe (Kept #82) -------------------------------------------------------------
interface GridCell { pair: string; timeframe: string; trades: number; total_r: number; expectancy_r: number; win_rate: number }
interface Grid { pairs: string[]; timeframes: string[]; cells: GridCell[] }
type HeatMetric = "expectancy_r" | "total_r" | "win_rate" | "trades";
const HEAT_TABS: [HeatMetric, string, string][] = [
  ["expectancy_r", "Per trade", "Average R per trade: blue makes money, red loses it, grey is about nothing"],
  ["total_r", "Total R", "All the R the cell added up to: blue gains, red losses"],
  ["win_rate", "Win rate", "Share of trades won (darker = higher). Read it with the R: a high win rate can still lose"],
  ["trades", "Trades", "How many trades (darker = more). Few trades = a number to distrust"],
];
const MIN_CELL_TRADES = 10;      // below this a cell is drawn faint: too few trades to mean much

/** Fill for a cell: diverging (blue gain / red loss / grey zero) for R, one blue hue for counts and rates.
 *  Colour is never alone: every cell prints its value and has a tooltip; the table is the accessible view. */
function heatFill(m: HeatMetric, v: number, scale: number): string {
  if (!Number.isFinite(v) || scale <= 0) return "var(--heat-mid)";
  if (m === "expectancy_r" || m === "total_r") {
    const t = Math.max(-1, Math.min(1, v / scale));
    const pct = Math.round(Math.abs(t) * 60);   // capped so the cell text (text ink) stays readable
    return `color-mix(in srgb, ${t >= 0 ? "var(--heat-pos)" : "var(--heat-neg)"} ${pct}%, var(--heat-mid))`;
  }
  const t = Math.max(0, Math.min(1, v / scale));
  return `color-mix(in srgb, var(--heat-pos) ${Math.round(t * 60)}%, var(--heat-mid))`;
}
const heatText = (m: HeatMetric, c: GridCell) =>
  m === "trades" ? String(c.trades) : m === "win_rate" ? pct(c.win_rate) : r2(m === "total_r" ? c.total_r : c.expectancy_r, "");

function HeatMaps({ grid, onPick, picked }: { grid: Grid; onPick: (pair: string, tf: string) => void;
                                              picked: { pair: string; tf: string } }) {
  const [m, setM] = useState<HeatMetric>("expectancy_r");
  const at = new Map(grid.cells.map((c) => [`${c.pair}|${c.timeframe}`, c]));
  const inner = grid.cells.filter((c) => c.pair !== "all" && c.timeframe !== "all");
  const vals = inner.map((c) => Math.abs(c[m] as number)).filter(Number.isFinite).sort((a, b) => a - b);
  // scale to the 90th percentile so one extreme cell doesn't wash out the rest
  const scale = m === "win_rate" ? 1 : vals.length ? vals[Math.min(vals.length - 1, Math.floor(vals.length * 0.9))] || 1 : 1;
  const cols = [...grid.timeframes, "all"];
  const rows = ["all", ...grid.pairs];
  const td = (pair: string, tf: string) => {
    const c = at.get(`${pair}|${tf}`);
    if (!c) return <td key={tf} className="heat-cell empty" />;
    const faint = c.trades < MIN_CELL_TRADES;
    const isPicked = (picked.pair || "all") === pair && (picked.tf || "all") === tf;
    const summary = (pair === "all" ? "All instruments" : pair) + " · " + (tf === "all" ? "all timeframes" : tf) + ": " +
      c.trades + " trades, " + r2(c.expectancy_r) + " per trade, " + r2(c.total_r) + " total, won " + pct(c.win_rate) +
      (faint ? ". Few trades: don't read much into it" : "") + ". Click to backtest just this.";
    return (
      <td key={tf} className={"heat-cell" + (faint ? " faint" : "") + (isPicked ? " picked" : "")}
          style={{ background: heatFill(m, c[m] as number, m === "trades" ? (vals[vals.length - 1] || 1) : scale) }}>
        <button type="button" title={summary} aria-label={summary}
                onClick={() => onPick(pair === "all" ? "" : pair, tf === "all" ? "" : tf)}>{heatText(m, c)}</button>
      </td>
    );
  };
  return (
    <div className="heatmaps">
      <div className="row-between">
        <h5>By instrument and timeframe <span className="muted small">click a cell to backtest just that</span></h5>
        <div className="segmented" role="tablist" aria-label="Heat map">
          {HEAT_TABS.map(([k, label, title]) => (
            <button key={k} role="tab" aria-selected={m === k} aria-pressed={m === k} title={title} onClick={() => setM(k)}>{label}</button>
          ))}
        </div>
      </div>
      <div className="heat-scroll">
        <table className="heat-table">
          <thead><tr><th scope="col">Instrument</th>{cols.map((t) => <th key={t} scope="col">{t === "all" ? "All" : t}</th>)}</tr></thead>
          <tbody>{rows.map((p) => (
            <tr key={p} className={p === "all" ? "heat-all" : undefined}>
              <th scope="row">{p === "all" ? "All instruments" : p}</th>{cols.map((t) => td(p, t))}</tr>))}</tbody>
        </table>
      </div>
      <p className="muted small">{HEAT_TABS.find(([k]) => k === m)?.[2]}. Faint = under {MIN_CELL_TRADES} trades.
        Picking the best cells from here is choosing on the same data: check a pick on unseen data (Run on: as found,
        then the test row) before trusting it.</p>
    </div>
  );
}

interface TuneStatus {
  running: boolean; strategy: string | null; error: string | null;
  progress: { tried?: number; variants_cached?: number; best?: number } | null;
  result: { changed: boolean; how: string; note?: string; steps?: string[]; tried?: number; start?: number; best?: number;
            rank_by?: RankBy; design?: Stats; test?: Stats; neighbours_r?: number | null; strategy?: StrategyFile } | null;
}

/** Tune a saved strategy (Kept #86, moved here from the finder's results): nudge every setting one step at a time
 *  on the design data only; offered as a new "(tuned)" copy, the original never changes. */
function TunePanel({ strategyId, onSaved }: { strategyId: string; onSaved?: () => void }) {
  const [st, setSt] = useState<TuneStatus | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const poll = () => fetch(`/api/plugins/backtest/tune/status?strategy=${encodeURIComponent(strategyId)}`)
    .then((r) => r.json()).then(setSt).catch(() => {});
  useEffect(() => { poll(); }, [strategyId]);                   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!st?.running || st.strategy !== strategyId) return;
    const t = setInterval(poll, 1000);
    return () => clearInterval(t);
  }, [st?.running, st?.strategy, strategyId]);                  // eslint-disable-line react-hooks/exhaustive-deps
  const start = () => {
    setSaved(null);
    fetch("/api/plugins/backtest/tune", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ strategy: strategyId }) })
      .then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.detail ?? r.statusText); return j; })
      .then(setSt).catch((e: Error) => setSt({ running: false, strategy: strategyId, error: e.message, progress: null, result: null }));
  };
  const save = (s: StrategyFile) => api.saveStrategy({ strategy: s, keep_both: true })
    .then((x) => { setSaved(`Saved as "${x.name}" (off). Pick it in the list to backtest it.`); onSaved?.(); })
    .catch((e: Error) => setSaved(e.message));
  const mine = st && st.strategy === strategyId;
  const busyElsewhere = st?.running && st.strategy !== strategyId;
  const r = mine ? st?.result : null;
  return (
    <div className="tune-panel">
      <div className="row-between">
        <h5>Tune <span className="muted small">nudge every setting one step at a time, on the design data only</span></h5>
        <button className="small-btn" onClick={start} disabled={!!st?.running}
                title={busyElsewhere ? `Tuning ${st?.strategy}: one at a time` : "Try each setting one step up and down; keep a change only if the design result improves"}>
          {mine && st?.running ? `Tuning… ${st.progress?.tried ?? 0} tried` : busyElsewhere ? "Tuning another…" : "Tune"}</button>
      </div>
      {mine && st?.error && <p className="banner small">{st.error}</p>}
      {r && <p className="muted small">Split: {r.how}.</p>}
      {r?.note && <p className="small">{r.note}</p>}
      {r && !r.note && !r.changed && <p className="small">Already at its best: no one-step change scored better on the design data
        ({r.tried} settings tried).</p>}
      {r?.changed && r.design && r.test && (
        <>
          <ul className="small">{r.steps?.map((s) => <li key={s}>{s}</li>)}</ul>
          <table className="track-record">
            <thead><tr><th /><th className="num">Trades</th><th className="num">Per trade</th><th className="num">Won</th></tr></thead>
            <tbody>
              <tr><th scope="row">Design (tuned on)</th><td className="num">{r.design.trades}</td>
                <td className="num">{fmtFit(r.start, r.rank_by)} → {fmtFit(r.best, r.rank_by)}</td><td className="num">{pct(r.design.win_rate)}</td></tr>
              <tr className="phase-unseen"><th scope="row">Test (unseen)</th><td className="num">{r.test.trades}</td>
                <td className={"num " + tone("expectancy_r", r.test.expectancy_r)}>{r2(r.test.expectancy_r)}</td><td className="num">{pct(r.test.win_rate)}</td></tr>
            </tbody>
          </table>
          <p className="muted small">One step away from the tuned settings, design averages {r2(r.neighbours_r)} per trade:
            close to the tuned score = a flat hill (robust); much lower = a sharp peak (likely luck). Trust the test row.</p>
          {r.strategy && (saved ? <p className="small">{saved}</p>
            : <button className="small-btn primary" onClick={() => save(r.strategy!)}>Save tuned copy</button>)}
        </>
      )}
    </div>
  );
}

/** A full backtest of one saved strategy: headline stats, winning and losing over time, every metric, by timeframe. */
export function BacktestPanel({ strategyId, onSaved }: { strategyId: string; onSaved?: () => void }) {
  const [data, setData] = useState<Backtest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState("");               // "" = the strategy's own stop mode
  const [scope, setScope] = useState<"found" | "everywhere">("found");   // Kept #81: as found by default
  const [showTrades, setShowTrades] = useState(false);
  const [inst, setInst] = useState("");               // "" = every instrument (Edward, 2026-11-25: filter and repaint)
  const [tf, setTf] = useState("");
  const [choices, setChoices] = useState<{ instruments: string[]; timeframes: string[] }>({ instruments: [], timeframes: [] });
  const modes = useStopModes();

  const run = (i = inst, t = tf) => {
    setBusy(true); setError(null);
    const q = new URLSearchParams({ strategy: strategyId, scope, ...(mode ? { stop_mode: mode } : {}),
                                    ...(i ? { pair: i } : {}), ...(t ? { timeframe: t } : {}) });
    fetch(`/api/plugins/backtest/backtest?${q}`)
      .then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.detail ?? r.statusText); return j; })
      .then((d: Backtest) => { setData(d); if (d.instruments?.length) setChoices({ instruments: d.instruments, timeframes: d.timeframes ?? [] }); })
      .catch((e: Error) => setError(e.message)).finally(() => setBusy(false));
  };
  const refilter = (i: string, t: string) => { setInst(i); setTf(t); run(i, t); };
  return (
    <div className="backtest">
      <div className="row-between">
        <h4>Backtest <span className="muted small">the whole history, this strategy's own exits, after spread</span></h4>
        <span className="row-end">
          <label className="small muted" title={"As found: only the instruments and timeframes the strategy was found on " +
            "(a saved find keeps them). Everywhere: the same rules on every instrument and timeframe. A real edge " +
            "usually shows up beyond where it was found; one that only lives on its own few charts is a warning sign."}>Run on{" "}
            <select value={scope} onChange={(e) => setScope(e.target.value as "found" | "everywhere")}>
              <option value="found">as found</option><option value="everywhere">everywhere</option></select></label>
          <label className="small muted" title="How stops behave in the rollover and news window (15m and 1h only)">Stop mode{" "}
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="">the strategy's own</option>
              {modes.map((m) => <option key={m.mode} value={m.mode}>{m.label}</option>)}</select></label>
          <button className="small-btn primary" onClick={() => run()} disabled={busy}>{busy ? "Running…" : data ? "Run again" : "Run backtest"}</button>
        </span>
      </div>
      {choices.instruments.length > 0 && (
        <div className="row-end backtest-filter small">
          <label>Instrument{" "}
            <select value={inst} onChange={(e) => refilter(e.target.value, tf)} disabled={busy}>
              <option value="">all {choices.instruments.length}</option>
              {choices.instruments.map((x) => <option key={x} value={x}>{x}</option>)}</select></label>
          <label>Timeframe{" "}
            <select value={tf} onChange={(e) => refilter(inst, e.target.value)} disabled={busy}>
              <option value="">all</option>
              {choices.timeframes.map((x) => <option key={x} value={x}>{x}</option>)}</select></label>
          {(inst || tf) && <button className="link small" onClick={() => refilter("", "")}>show all</button>}
        </div>
      )}
      {error && <p className="banner small">{error} (is the strategy saved?)</p>}
      <TunePanel strategyId={strategyId} onSaved={onSaved} />
      {data && data.trades === 0 && <p className="muted">{data.summary}</p>}
      {data?.grid && data.grid.cells.length > 1 && (
        <HeatMaps grid={data.grid} picked={{ pair: inst, tf }} onPick={(i, t) => refilter(i, t)} />
      )}
      {data && data.trades > 0 && (
        <>
          <div className="stat-grid">
            <div><span>Trades</span><strong>{data.trades.toLocaleString()}</strong></div>
            <div className={tone("win_rate", data.win_rate, data)}><span>Won</span><strong>{pct(data.win_rate)}</strong></div>
            <div className={tone("expectancy_r", data.expectancy_r)}><span>Per trade</span><strong>{r2(data.expectancy_r)}</strong></div>
            <div className={tone("total_r", data.total_r)}><span>Total</span><strong>{r2(data.total_r)}</strong></div>
            <div className={tone("profit_factor", data.profit_factor)}><span>Profit factor</span><strong>{data.profit_factor ?? "–"}</strong></div>
            <div className={tone("max_drawdown_r", data.max_drawdown_r)}><span>Max drawdown</span><strong>{data.max_drawdown_r?.toFixed(1)}R</strong></div>
            <div className={tone("longest_losing_streak", data.longest_losing_streak)}><span>Worst losing run</span><strong>{data.longest_losing_streak}</strong></div>
            <div className={tone("money", (data.money?.end ?? 0) - (data.money?.start ?? 0))}><span>Money ({data.money?.risk_percent}% risk)</span>
              <strong>{Math.round(data.money?.start ?? 0).toLocaleString()} → {Math.round(data.money?.end ?? 0).toLocaleString()}</strong></div>
          </div>
          {data.phases && data.phases.length > 0 && <Phases data={data} chosenMode={mode} />}
          {data.equity && data.monthly && data.rolling && (
            <OverTimeCharts data={{ equity: data.equity, monthly: data.monthly, rolling: data.rolling }} />
          )}
          {data.metrics && <MetricGroups metrics={data.metrics} />}
          <table className="track-record">
            <thead><tr><th>Timeframe</th><th className="num">Trades</th><th className="num">Won</th><th className="num">Total</th></tr></thead>
            <tbody>{data.by_timeframe?.map((t) => (
              <tr key={t.key}><th scope="row">{t.key}</th><td className="num">{t.trades}</td><td className="num">{pct(t.win_rate)}</td>
                <td className="num">{r2(t.total_r)}</td></tr>))}</tbody>
          </table>
          {data.trades_list && (
            <div className="trades">
              <button className="link fold small" onClick={() => setShowTrades(!showTrades)} aria-expanded={showTrades}>
                {showTrades ? "▾" : "▸"} Trades ({data.trades_list.length < (data.trades_listed_of ?? 0)
                  ? `newest ${data.trades_list.length.toLocaleString()} of ${data.trades_listed_of?.toLocaleString()}`
                  : data.trades_list.length.toLocaleString()}) · stop mode: {data.stop_mode_label}</button>
              {showTrades && <RowsTable rows={data.trades_list} columns={TRADE_COLS} placeholder="Search instrument, signal, exit…"
                rowClass={(t) => ((t.r ?? 0) > 0 ? "row-win" : (t.r ?? 0) < 0 ? "row-loss" : undefined)} />}
            </div>
          )}
          <p className="muted small">{data.limitations}</p>
        </>
      )}
    </div>
  );
}

const day = (iso: string | null) => (iso ? iso.slice(0, 10) : "");

/** Before / design / (validation) / test / since found, with the finder's own numbers alongside. Only the test
 *  and "since found" rows are honest evidence: design is what the find was picked on. */
function Phases({ data, chosenMode }: { data: Backtest; chosenMode: string }) {
  const rows = (data.phases ?? []).filter((p) => p.trades > 0 || p.finder);
  const other = !!chosenMode && !!data.found?.stop_mode && chosenMode !== data.found.stop_mode;
  const differs = (p: Phase) => !!p.finder && data.scope === "found" && !other &&
    (p.finder.trades !== p.trades || Math.abs((p.finder.expectancy_r ?? 0) - (p.expectancy_r ?? 0)) > 0.005);
  return (
    <div className="phases">
      <h5>When it was found <span className="muted small">trust the unseen rows (test, since found), not design</span></h5>
      <table className="track-record">
        <thead><tr><th>Part of history</th><th>Dates</th><th className="num">Trades</th><th className="num">Won</th>
          <th className="num">Per trade</th><th className="num">Total</th><th className="num">Finder said</th></tr></thead>
        <tbody>{rows.map((p) => (
          <tr key={p.phase} className={p.phase === "test" || p.phase === "since" ? "phase-unseen" : undefined}>
            <th scope="row">{p.label}</th>
            <td className="small muted">{day(p.from) || "start"} → {day(p.to) || "now"}</td>
            <td className="num">{p.trades}</td><td className="num">{pct(p.win_rate)}</td>
            <td className={"num " + tone("expectancy_r", p.expectancy_r)}>{r2(p.expectancy_r)}</td>
            <td className="num">{r2(p.total_r)}</td>
            <td className={"num " + (differs(p) ? "bad-text" : "muted")}
                title={differs(p) ? "Different from the finder: please tell Claude (this should never happen)" : undefined}>
              {p.finder ? r2(p.finder.expectancy_r) + " · " + p.finder.trades : ""}</td>
          </tr>))}</tbody>
      </table>
      {data.scope === "everywhere" && <p className="muted small">Everywhere: the finder's numbers were for its own
        instruments and timeframes only, so they won't match here.</p>}
      {other && <p className="muted small">A different stop mode from the one it was found with ({data.found?.stop_mode}),
        so the finder's numbers won't match.</p>}
    </div>
  );
}

interface Details {
  trades?: number; win_rate?: number; avg_win_r?: number | null; avg_loss_r?: number | null; profit_factor?: number | null;
  total_r?: number; max_drawdown_r?: number; per_month?: number; pairs?: number; pairs_in_profit?: number; pairs_rated?: number;
  best_pair?: [string, number] | null; worst_pair?: [string, number] | null; first?: string; last?: string;
  by_timeframe?: Record<string, { trades: number; expectancy_r: number }>;
  by_pair?: { top: PairRow[]; bottom: PairRow[]; rated?: number };
}
interface PairRow { pair: string; trades: number; r: number; design_r: number | null; design_trades: number;
  test_r: number | null; test_trades: number }
type Stats = { trades: number; expectancy_r: number | null; win_rate: number | null; max_drawdown_r?: number;
  range?: [number | null, number | null]; sharpe?: number | null };
interface Tuned {
  params: Record<string, Record<string, number>>; changed: boolean; steps: string[]; tried: number;
  design: Stats; test: Stats; neighbours_r: number | null; details: Details; strategy: StrategyFile; when: string[];
  filters_when?: string[]; exit_when?: string | null; start?: number; best?: number; rank_by?: RankBy;
}
interface Find {
  name: string; trigger: string; triggers: string[]; filters: number[]; exit: number; exit_signal: number;
  exit_text: string; filter_text: string[]; exit_signal_name: string | null; details: Details; tuned?: Tuned | null;
  design: Stats; validation?: Stats; test: Stats;
  cuts_failed?: string[];
  deflated?: { sr: number; sr0: number; trades: number; trials: number; skew: number; kurtosis: number;
               psr: number; dsr: number } | null;
  strategy: StrategyFile;
}
type ListSet = "standard" | "all" | "heavy" | "custom";        // custom: your own selection (#94)

interface Progress {
  stage?: string; done?: number; total?: number; trigger?: string; when?: string; timeframe?: string;
  events?: number; exits?: number; filters?: number; combinations?: number; find?: string; tried?: number;
  variants_cached?: number; best?: number | null; note?: string;
  pair?: string; pair_no?: number; pairs_total?: number;     // Kept #77: where it is inside a timeframe
  workers?: number; from_cache?: number;                     // Kept #78
  running?: { trigger: string; timeframe?: string; pair?: string; pair_no?: number; pairs_total?: number }[];
  algorithm?: Algorithm; evaluated?: number; restarts?: number; optima?: number; moves?: number;
  generation?: number; stale?: number; patience?: number; rank_by?: RankBy;
}

type Algorithm = "random" | "local" | "genetic";
type RankBy = "mean" | "lower" | "sharpe" | "win_rate";
type ExitSet = "triggers" | "all" | "heavy" | "custom";
const ALGO_TEXT: Record<Algorithm, string> = {
  random: "Tries combinations in a shuffled order, each once: a fair sample, the honest baseline.",
  local: "Hill climbing: start somewhere random, keep making the one change (a trigger, filter, exit) that scores better, restart when stuck.",
  genetic: "A population that breeds: the best survive, children mix their parents' triggers, filters and exits, and sometimes mutate.",
};
const RANK_TEXT: Record<RankBy, string> = {
  mean: "average R per trade", lower: "low end of the R range (punishes small samples)",
  sharpe: "Sharpe ratio (annualised)", win_rate: "win rate",
};
/** A fitness number in the units of what it measures. */
const fmtFit = (v: number | null | undefined, by: RankBy | undefined) =>
  v == null ? "–" : by === "sharpe" ? v.toFixed(2) : by === "win_rate" ? pct(v) : r2(v);
const fit = (s: Stats | undefined, by: RankBy | undefined) => !s ? "–" : fmtFit(
  by === "sharpe" ? s.sharpe : by === "win_rate" ? s.win_rate : by === "lower" ? s.range?.[0] : s.expectancy_r, by);

// Kept #79: sort the finds by any column ("rank" = the finder's own order: passing cuts first, then fitness).
type SortKey = "rank" | "name" | "design" | "validation" | "test" | "dsr" | "won" | "drawdown" | "trades";
const SORT_VALUE: Record<Exclude<SortKey, "rank" | "name">, (f: Find) => number | null | undefined> = {
  design: (f) => f.design.expectancy_r, validation: (f) => f.validation?.expectancy_r, test: (f) => f.test.expectancy_r,
  dsr: (f) => f.deflated?.dsr, won: (f) => f.details?.win_rate, drawdown: (f) => f.design.max_drawdown_r,
  trades: (f) => f.design.trades,
};
function sortFinds(finds: Find[], key: SortKey, desc: boolean): Find[] {
  if (key === "rank") return desc ? finds : [...finds].reverse();
  const out = [...finds];
  if (key === "name") out.sort((a, b) => a.name.localeCompare(b.name));
  else {
    const v = SORT_VALUE[key];
    out.sort((a, b) => (v(a) ?? -Infinity) - (v(b) ?? -Infinity));   // blanks last when descending
  }
  return desc && key !== "name" ? out.reverse() : !desc && key === "name" ? out.reverse() : out;
}
const SHOW_CHOICES = [10, 30, 100, 200];

type Risk = "cautious" | "balanced" | "bold";
interface Preset { stops: number[]; targets: number[]; min_trades: number; max_drawdown_r: number | null }

const RISK_TEXT: Record<Risk, string> = {
  cautious: "Wider stops, modest targets, needs lots of trades, small drawdowns only.",
  balanced: "A spread of stops and targets; moderate drawdown limit.",
  bold: "Tight stops, big targets (2-3x the risk): fewer wins, bigger ones, no drawdown limit.",
};
const ALL_TFS = ["15m", "1h", "4h", "D", "W"];
const STOP_CHOICES = [0.5, 1, 1.5, 2, 3];
const TARGET_CHOICES = [1, 1.5, 2, 3, 4];

function toggle<T>(list: T[], v: T): T[] {
  return list.includes(v) ? list.filter((x) => x !== v) : [...list, v].sort((a, b) => (a as number) - (b as number));
}

const pairText = (x: PairRow) =>
  `${x.pair} ${r2(x.r)} (design ${r2(x.design_r)}, test ${r2(x.test_r)} over ${x.test_trades})`;

/** Words for where the finder has got to: what it's caching, how much so far. */
function describe(p: Progress | undefined): string {
  if (p?.note) return `${p.note[0].toUpperCase()}${p.note.slice(1)}…`;
  if (!p || !p.stage || p.stage === "starting") return "Starting: loading the full history…";
  if (p.stage === "loading") return `Loading the history: ${p.pair} on ${p.timeframe} ` +
    `(${(p.done ?? 0) + 1} of ${p.total}). Stop works here too.`;
  if (p.stage === "tuning") return `Tuning the best finds: ${p.done ?? 0} of ${p.total} done` +
    (p.find ? `; now "${p.find}" (${p.tried ?? 0} settings tried, ${p.variants_cached ?? 0} trigger versions cached` +
      (p.best != null ? `, best so far ${r2(p.best)} on design data)` : ")") : "") + ".";
  const bestText = p.best != null ? `; best so far ${p.rank_by === "sharpe" ? p.best.toFixed(2) : p.rank_by === "win_rate" ? pct(p.best) : r2(p.best)} on the search slice` : "";
  if (p.stage === "searching" && p.algorithm === "local") return `Local search: ${p.evaluated?.toLocaleString()} candidates ` +
    `evaluated${p.total && p.total < 2_000_000 ? ` of ${p.total.toLocaleString()}` : ""}; ${p.restarts} start${p.restarts === 1 ? "" : "s"}, ` +
    `${p.moves} improving moves, ${p.optima} local optima found${bestText}.`;
  if (p.stage === "searching" && p.algorithm === "genetic") return `Genetic algorithm: generation ${p.generation}, ` +
    `${p.evaluated?.toLocaleString()} candidates evaluated${bestText}. Stops after ${p.patience} generations without a better ` +
    `validation score (now ${p.stale}).`;
  if (p.stage === "searching") return `Searching: ${p.done?.toLocaleString()} of ${p.total?.toLocaleString()} combinations tried ` +
    `(${p.combinations?.toLocaleString()} possible), over ${p.events?.toLocaleString()} cached trades.`;
  const pctDone = p.total ? Math.round((100 * (p.done ?? 0)) / p.total) : 0;
  const cached = p.from_cache ? ` ${p.from_cache} trigger${p.from_cache === 1 ? "" : "s"} came from the saved history.` : "";
  if (p.workers && p.running?.length) return `Caching with ${p.workers} workers: ` +
    p.running.map((w) => `${w.trigger} (${w.timeframe ?? "…"}${w.pair ? `, ${w.pair} ${w.pair_no}/${w.pairs_total}` : ""})`).join("; ") +
    `. Step ${p.done}/${p.total} (${pctDone}%).${cached}`;
  return `Caching ${p.trigger} (${p.when}) on ${p.timeframe}` +
    (p.pair ? `, ${p.pair} (${p.pair_no} of ${p.pairs_total})` : "") +
    `: ${p.events != null ? `${p.events.toLocaleString()} trades found so far, ` : ""}` +
    `each scored with ${p.exits} exit choices and checked against ${p.filters} filters. Step ${p.done}/${p.total} (${pctDone}%).`;
}

/** The strategy finder: risk choices first, then a search that ranks on older data and tests on newer. */
export function FinderPanel({ onSaved }: { onSaved: () => void }) {
  const [status, setStatus] = useState<{ state: string; progress: Progress; error: string | null;
    result: { tried: number; ranked: number; design_test_correlation: number | null; cutoff: string | null;
              best: Find[]; how: string; combinations?: number; span?: [string, string] | null;
              stopped_early?: boolean; search?: string; capped?: boolean; tuned?: number; resumed?: boolean;
              algorithm?: Algorithm; rank_by?: RankBy; rank_text?: string; evaluated?: number; validation_cutoff?: string;
              generations?: { generation: number; best: number; validation: number | null }[];
              restarts?: number; optima?: number; partial_triggers?: number | null; deduped?: Deduped | null;
              walk_forward?: WalkForward; cost_check?: CostCheck; options?: RunOptions } | null;
    options?: RunOptions | null;
    saved_at?: string | null; running_now?: boolean; tuning?: string | null;
    tune_progress?: { tried?: number; best?: number } | null;
    run?: { id: string; finished_at: string | null; from_disk?: boolean } | null;
    resources?: Resources | null; peak_mb?: number | null } | null>(null);
  // finished runs kept on disk (Edward, 2026-12-09: #212's week-long result was lost when the PC went off)
  const [runs, setRuns] = useState<{ runs: SavedRun[]; keep_days: number; keep_newest: number } | null>(null);
  const [pickRun, setPickRun] = useState("");
  const [algorithm, setAlgorithm] = useState<Algorithm>("random");
  const [rankBy, setRankBy] = useState<RankBy>("mean");
  const [exitSet, setExitSet] = useState<ExitSet>("triggers");
  const [exitCounts, setExitCounts] = useState<Record<ExitSet, number> | null>(null);
  const [triggerSet, setTriggerSet] = useState<ListSet>("standard");
  const [filterSet, setFilterSet] = useState<ListSet>("all");
  const [selection, setSelection] = useState<Selection>(() => loadSelection());     // Kept #94
  const [setCounts, setSetCounts] = useState<{ triggers: Record<ListSet, number>; filters: Record<ListSet, number> } | null>(null);
  const [useMinTrades, setUseMinTrades] = useState(true);
  const [useMaxDd, setUseMaxDd] = useState(true);
  const [population, setPopulation] = useState(60);
  const [patience, setPatience] = useState(15);
  const [allPairs, setAllPairs] = useState<string[]>([]);
  const [pairs, setPairs] = useState<string[] | null>(null);   // null = every pair
  const [presets, setPresets] = useState<Record<Risk, Preset> | null>(null);
  const [risk, setRisk] = useState<Risk>("balanced");
  const [stops, setStops] = useState<number[]>([1, 1.5, 2]);
  const [targets, setTargets] = useState<number[]>([1, 1.5, 2]);
  const [tfs, setTfs] = useState<string[]>(ALL_TFS);
  const [minTrades, setMinTrades] = useState(60);
  const [maxDd, setMaxDd] = useState<string>("60");
  const [saved, setSaved] = useState<Record<string, string>>({});
  const [windowDays, setWindowDays] = useState(0);            // 0 = all the history there is
  const [maxTriggers, setMaxTriggers] = useState(1);
  const [maxFilters, setMaxFilters] = useState(2);
  const [exitSignals, setExitSignals] = useState<"off" | "with" | "both">("both");
  const [stopMode, setStopMode] = useState("broker");
  const [maxComb, setMaxComb] = useState<string>("3000");     // "" = every combination
  const [workers, setWorkers] = useState(4);                  // Kept #78
  const [similarity, setSimilarity] = useState(97);           // Kept #95: % alike to drop a duplicate (0 = off)
  const [reuseHistory, setReuseHistory] = useState(true);
  const [walkForward, setWalkForward] = useState(false);        // Kept #113
  const [wfDesign, setWfDesign] = useState(730);
  const [wfTest, setWfTest] = useState(182);
  const [costCheck, setCostCheck] = useState(false);            // Kept #114
  const [min15, setMin15] = useState(2);                          // Kept #143: tightest stop tried on 15m (0 = any)
  const [open, setOpen] = useState<string | null>(null);
  const [show, setShow] = useState(30);                           // Kept #79: how many finds to list
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "rank", desc: true });
  const sortBy = (key: SortKey) => setSort((s) => (s.key === key ? { key, desc: !s.desc } : { key, desc: key !== "drawdown" }));
  const head = (key: SortKey, label: string, title?: string) => (
    <button type="button" className="sort-head" title={title} onClick={() => sortBy(key)}
            aria-label={`Sort by ${label}`}>{label}{sort.key === key ? (sort.desc ? " ▾" : " ▴") : ""}</button>);
  const modes = useStopModes();

  const choosePreset = (r: Risk, all = presets) => {
    setRisk(r);
    const p = all?.[r];
    if (!p) return;
    setStops(p.stops); setTargets(p.targets); setMinTrades(p.min_trades);
    setMaxDd(p.max_drawdown_r == null ? "" : String(p.max_drawdown_r));
  };

  const poll = () => fetch("/api/plugins/backtest/finder/status").then((r) => r.json()).then(setStatus).catch(() => {});
  useEffect(() => {
    poll();
    fetch("/api/plugins/backtest/finder/presets").then((r) => r.json())
      .then((d) => {
        setPresets(d.presets); choosePreset("balanced", d.presets); setAllPairs(d.pairs ?? []);
        const counts = (o: Record<string, unknown[]>) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v.length]));
        if (d.exit_sets) setExitCounts(counts(d.exit_sets) as Record<ExitSet, number>);
        if (d.trigger_sets && d.filter_sets) setSetCounts({ triggers: counts(d.trigger_sets) as Record<ListSet, number>,
                                                            filters: counts(d.filter_sets) as Record<ListSet, number> });
      }).catch(() => {});
  }, []);
  // Kept #238 (2026-12-01): while a search runs (and after it), the form shows THAT search's settings, not the
  // defaults. Once per search, after the presets (which set the balanced defaults) have loaded.
  const runOpts = status?.options ?? status?.result?.options ?? null;
  const runKey = runOpts ? JSON.stringify(runOpts) : "";
  const shownRun = useRef("");
  useEffect(() => {
    if (!runOpts || !presets || shownRun.current === runKey) return;
    shownRun.current = runKey;
    const o = runOpts;
    const named = <T extends string>(v: string | unknown[]): T => (Array.isArray(v) ? "custom" : v) as T;
    if (o.risk === "cautious" || o.risk === "balanced" || o.risk === "bold") setRisk(o.risk);
    if (o.stops?.length) setStops(o.stops);
    if (o.targets?.length) setTargets(o.targets);
    setTfs(o.timeframes?.length ? o.timeframes : ALL_TFS);
    if (o.min_trades != null) { setUseMinTrades(o.min_trades > 0); if (o.min_trades > 0) setMinTrades(o.min_trades); }
    if (o.max_drawdown_r !== undefined) {
      setUseMaxDd(o.max_drawdown_r != null);
      if (o.max_drawdown_r != null) setMaxDd(String(o.max_drawdown_r));
    }
    setWindowDays(o.window_days ?? 0);
    if (o.max_triggers) setMaxTriggers(o.max_triggers);
    if (o.max_filters != null) setMaxFilters(o.max_filters);
    if (o.exit_signals) setExitSignals(o.exit_signals);
    if (o.exit_set) setExitSet(named<ExitSet>(o.exit_set));
    if (o.trigger_set) setTriggerSet(named<ListSet>(o.trigger_set));
    if (o.filter_set) setFilterSet(named<ListSet>(o.filter_set));
    // a custom list is the search's own (found by the bug hunt, 2 Dec 2026): load it into the selection, or the form
    // would say "custom" over whatever this browser last saved, and Run would start a different search
    const rows = (v: unknown): unknown[] | null => (Array.isArray(v) ? v : null);
    const cell = (r: unknown, i: number) => (Array.isArray(r) ? String(r[i] ?? "") : i === 0 ? String(r) : "");
    const tl = rows(o.trigger_set), fl = rows(o.filter_set), el = rows(o.exit_set);
    if (tl || fl || el) {
      setSelection((cur) => ({
        triggers: tl ? tl.map((r) => ({ name: cell(r, 0), when: cell(r, 1) || cell(r, 0) })) : cur.triggers,
        filters: fl ? fl.map((r) => ({ when: cell(r, 0), timeframe: cell(r, 1) || "same" })) : cur.filters,
        exits: el ? el.map((r) => ({ name: cell(r, 0), when: cell(r, 1) || cell(r, 0) })) : cur.exits,
      }));
    }
    if (o.stop_mode) setStopMode(o.stop_mode);
    setMaxComb(o.max_combinations == null ? "" : String(o.max_combinations));
    if (o.workers) setWorkers(o.workers);
    if (o.reuse_history != null) setReuseHistory(o.reuse_history);
    if (o.similarity != null) setSimilarity(Math.round(o.similarity * 100));
    if (o.walk_forward != null) setWalkForward(o.walk_forward);
    if (o.wf_design_days) setWfDesign(o.wf_design_days);
    if (o.wf_test_days) setWfTest(o.wf_test_days);
    if (o.cost_check != null) setCostCheck(o.cost_check);
    if (o.min_stop_atr) setMin15(o.min_stop_atr["15m"] ?? 0);
    if (o.algorithm) setAlgorithm(o.algorithm as Algorithm);
    if (o.rank_by) setRankBy(o.rank_by as RankBy);
    if (o.population) setPopulation(o.population);
    if (o.patience) setPatience(o.patience);
    setPairs(o.pairs?.length ? o.pairs : null);
    if (o.top) setShow(o.top);
  }, [runKey, presets]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (status?.state !== "running" && status?.state !== "paused" && !status?.tuning) return;
    const id = setInterval(poll, 1000);
    return () => clearInterval(id);
  }, [status?.state, status?.tuning]);

  // the past-runs list: again whenever a run is written or shown
  useEffect(() => {
    fetch("/api/plugins/backtest/finder/runs").then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (d) { setRuns(d); setPickRun((cur) => cur || d.shown || d.runs[0]?.id || ""); } })
      .catch(() => {});
  }, [status?.run?.id, status?.state]);
  const loadRun = () => fetch(`/api/plugins/backtest/finder/runs/${encodeURIComponent(pickRun)}/load`, { method: "POST" })
    .then(async (r) => { const d = await r.json();
      if (!r.ok) { setStatus((st) => (st ? { ...st, error: d.detail ?? r.statusText } : st)); return; }
      setStatus(d); });

  // the search's settings, shared by the finder and the null test (Kept #112)
  const searchBody = () => ({ risk, stops, targets, timeframes: tfs, min_trades: useMinTrades ? minTrades : 0,
                           max_drawdown_r: !useMaxDd || maxDd === "" ? null : Number(maxDd), top: show,
                           window_days: windowDays || null, max_triggers: maxTriggers, max_filters: maxFilters,
                           exit_signals: exitSignals, exit_set: exitSet, stop_mode: stopMode,
                           trigger_set: triggerSet, filter_set: filterSet,
                           ...selectionBody(selection, { triggers: triggerSet === "custom", filters: filterSet === "custom",
                                                         exits: exitSignals !== "off" && exitSet === "custom" }),
                           max_combinations: maxComb.trim() === "" ? null : Math.max(1, Number(maxComb)),
                           workers, reuse_history: reuseHistory, similarity: similarity / 100,
                           walk_forward: walkForward, wf_design_days: wfDesign, wf_test_days: wfTest, cost_check: costCheck,
                           min_stop_atr: min15 > 0 ? { "15m": min15 } : {},
                           algorithm, rank_by: rankBy, population, patience,
                           pairs: pairs ?? [], tune: 0 });
  const start = () => fetch("/api/plugins/backtest/finder/start", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(searchBody()) })
    .then(async (r) => { const d = await r.json();
      if (!r.ok) { setStatus((st) => ({ ...(st ?? { state: "idle", progress: {}, result: null }), error: d.detail ?? r.statusText })); return; }
      setStatus(d); });
  const [stopping, setStopping] = useState(false);    // Kept #77: show that the stop was heard
  const control = (action: "pause" | "resume" | "stop") => {
    if (action === "stop") setStopping(true);
    // Resume carries on with the workers box next to it (Edward, 2026-12-10: "use 2 instead of 4 cores")
    const body = action === "resume" ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ workers }) } : {};
    return fetch(`/api/plugins/backtest/finder/${action}`, { method: "POST", ...body }).then((r) => r.json()).then(setStatus);
  };
  // tuning moved to the backtester (Kept #86, 2026-11-29): save a find, then Tune under its backtest

  const save = (f: Find) => api.saveStrategy({ strategy: f.strategy, keep_both: true })
    .then((s) => { setSaved({ ...saved, [f.name]: `saved as "${s.name}" (off)` }); onSaved(); })
    .catch((e: Error) => setSaved({ ...saved, [f.name]: e.message }));

  const paused = status?.state === "paused";
  const running = status?.state === "running" || paused;
  useEffect(() => { if (!running) setStopping(false); }, [running]);
  const res = status?.result;
  const p = status?.progress;
  const combos = stops.length * targets.length;
  const guidedRes = !!res?.algorithm && res.algorithm !== "random";
  const rankCol = !!res?.rank_by && res.rank_by !== "mean";
  const nCols = 9 + (guidedRes ? 1 : 0) + (rankCol ? 1 : 0);
  return (
    <div className="finder">
      <h4>Strategy finder <span className="muted small">tries trigger + filter + exit combinations</span></h4>

      <fieldset className="finder-opts" disabled={running}>
        {/* a two-column table like the strategy builder (Edward, 2026-11-25: the flow layout was hard to read) */}
        <table className="finder-form">
          <tbody>
            <tr><th scope="row">Risk</th><td>
              <div className="segmented">
                {(["cautious", "balanced", "bold"] as Risk[]).map((r) => (
                  <button key={r} className={risk === r ? "active" : undefined} onClick={() => choosePreset(r)}>
                    {r[0].toUpperCase() + r.slice(1)}</button>))}
              </div>
              <span className="muted small"> {RISK_TEXT[risk]}</span></td></tr>
            <tr><th scope="row" title="How the finder searches. The guided searches (local, genetic) score on the oldest ~49% of history, pick finalists on the next ~21% (validation) and keep the newest 30% unseen (test).">Algorithm</th><td>
              <div className="segmented">
                {([["random", "Random sample"], ["local", "Local search"], ["genetic", "Genetic"]] as const).map(([v, l]) => (
                  <button key={v} className={algorithm === v ? "active" : undefined} onClick={() => setAlgorithm(v)}>{l}</button>))}
              </div>
              <span className="muted small"> {ALGO_TEXT[algorithm]}</span>
              {algorithm === "genetic" && (
                <div className="sub-row">
                  <label title="Candidates alive in each generation">Population <input type="number" min={10} max={1000} value={population}
                    onChange={(e) => setPopulation(Number(e.target.value))} className="num-input" /></label>
                  <label title="Stop after this many generations without a better validation score (early stopping: the guard against overfitting the search slice)">
                    stop after <input type="number" min={2} max={500} value={patience}
                    onChange={(e) => setPatience(Number(e.target.value))} className="num-input" /> generations without improvement</label>
                </div>)}</td></tr>
            <tr><th scope="row" title="How far away the stop-loss goes, in ATR (the instrument's typical candle size)">Stop losses</th><td>
              {STOP_CHOICES.map((v) => (
                <label key={v} className="chip-check"><input type="checkbox" checked={stops.includes(v)}
                  onChange={() => setStops(toggle(stops, v))} />{v} ATR</label>))}
              <div className="sub-row small" title="On 15m the spread and noise are big next to a small ATR, so tight stops get blown quickly. Tighter stops than this aren't tried on 15m; higher timeframes keep every stop. 0 = no minimum.">
                on 15m, only stops of at least <input type="number" min={0} max={10} step={0.5} value={min15}
                  onChange={(e) => setMin15(Math.max(0, Number(e.target.value)))} className="num-input" /> ATR
                {min15 > 0 && stops.some((v) => v < min15) && (!tfs.length || tfs.includes("15m")) &&
                  <span className="muted"> ({stops.filter((v) => v < min15).join(", ")} ATR: other timeframes only)</span>}
              </div></td></tr>
            <tr><th scope="row" title="Target as a multiple of the stop distance (reward:risk)">Targets</th><td>
              {TARGET_CHOICES.map((v) => (
                <label key={v} className="chip-check"><input type="checkbox" checked={targets.includes(v)}
                  onChange={() => setTargets(toggle(targets, v))} />{v}× risk</label>))}
              <span className="muted small"> {combos} stop × target choice{combos === 1 ? "" : "s"}</span></td></tr>
            <tr><th scope="row">Timeframes</th><td>
              {ALL_TFS.map((v) => (
                <label key={v} className="chip-check"><input type="checkbox" checked={tfs.includes(v)}
                  onChange={() => setTfs(tfs.includes(v) ? tfs.filter((x) => x !== v) : ALL_TFS.filter((x) => x === v || tfs.includes(x)))} />{v}</label>))}</td></tr>
            <tr><th scope="row" title="Fewer instruments = a much faster search (caching time grows with the number of instruments)">Instruments</th><td>
              <label className="chip-check"><input type="checkbox" checked={pairs === null}
                onChange={() => setPairs(pairs === null ? ["EURUSD", "GBPUSD", "USDJPY"] : null)} />all {allPairs.length || 28}</label>
              {pairs !== null && <span className="muted small">{pairs.length} chosen</span>}
              {pairs !== null && (
                <div className="sub-row pair-chips">
                  {allPairs.map((x) => (
                    <label key={x} className="chip-check"><input type="checkbox" checked={pairs.includes(x)}
                      onChange={() => setPairs(pairs.includes(x) ? pairs.filter((y) => y !== x) : [...pairs, x].sort())} />{x}</label>))}
                </div>)}</td></tr>
            <tr><th scope="row" title="How much history to test on (the newest part). Longer = more trades, older markets.">Backtest window</th><td>
              <select value={windowDays} onChange={(e) => setWindowDays(Number(e.target.value))}>
                {[[0, "all history"], [182, "6 months"], [365, "1 year"], [730, "2 years"], [1095, "3 years"], [1826, "5 years"]]
                  .map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></td></tr>
            <tr><th scope="row" title="Several triggers must ALL fire within 3 candles of each other (confluence). 'Every indicator' adds a trigger for each indicator in the registry; caching time and memory grow with the number of triggers.">Triggers</th><td>
              up to <select value={maxTriggers} onChange={(e) => setMaxTriggers(Number(e.target.value))}>
                {[1, 2, 3].map((v) => <option key={v} value={v}>{v === 1 ? "1" : `${v} (all within 3 candles)`}</option>)}</select>{" "}
              from <select value={triggerSet} onChange={(e) => setTriggerSet(e.target.value as ListSet)}>
                <option value="standard">the standard list{setCounts ? ` (${setCounts.triggers.standard})` : ""}</option>
                <option value="all">every indicator{setCounts ? ` (${setCounts.triggers.all}, slower)` : " (slower)"}</option>
                <option value="heavy">every indicator + chart patterns{setCounts ? ` (${setCounts.triggers.heavy}, slowest)` : ""}</option>
                <option value="custom">my selection ({selection.triggers.filter((r) => r.when.trim()).length})</option>
              </select></td></tr>
            <tr><th scope="row" title="Filters: states like 'close above EMA(50)' or 'RSI below 70', on the same timeframe and the next one up. Cheap to cache.">Filters</th><td>
              up to <select value={maxFilters} onChange={(e) => setMaxFilters(Number(e.target.value))}>
                {[0, 1, 2, 3, 4, 5, 6].map((v) => <option key={v} value={v}>{v}</option>)}</select>{" "}
              from <select value={filterSet} onChange={(e) => setFilterSet(e.target.value as ListSet)}>
                <option value="standard">the standard list{setCounts ? ` (${setCounts.filters.standard})` : ""}</option>
                <option value="all">every indicator{setCounts ? ` (${setCounts.filters.all})` : ""}</option>
                <option value="heavy">every indicator + slow ones{setCounts ? ` (${setCounts.filters.heavy})` : ""}</option>
                <option value="custom">my selection ({selection.filters.filter((r) => r.when.trim()).length})</option>
              </select></td></tr>
            <tr><th scope="row" title="Exit signals close a trade early, before the stop or target, e.g. enter on a MACD cross and exit when RSI gets overbought. 'Every indicator' roughly triples the caching time.">Exit signals</th><td>
              <div className="segmented">
                {([["off", "Without"], ["with", "With"], ["both", "Both"]] as const).map(([v, l]) => (
                  <button key={v} className={exitSignals === v ? "active" : undefined} onClick={() => setExitSignals(v)}>{l}</button>))}
              </div>{" "}
              {exitSignals !== "off" && (
                <select value={exitSet} onChange={(e) => setExitSet(e.target.value as ExitSet)} title="Which exit signals to try">
                  <option value="triggers">triggers reversed{exitCounts ? ` (${exitCounts.triggers})` : ""}</option>
                  <option value="all">every indicator{exitCounts ? ` (${exitCounts.all}, ~3× slower caching)` : ""}</option>
                  <option value="heavy">every indicator + chart patterns{exitCounts ? ` (${exitCounts.heavy}, slowest)` : " (slowest)"}</option>
                  <option value="custom">my selection ({selection.exits.filter((r) => r.when.trim()).length})</option>
                </select>)}</td></tr>
            <tr><th scope="row" title="How stops behave in the rollover and news window (changes 15m and 1h only)">Stop mode</th><td>
              <select value={stopMode} onChange={(e) => setStopMode(e.target.value)}>
                {(modes.length ? modes : [{ mode: "broker", label: "Normal broker stop" }]).map((m) =>
                  <option key={m.mode} value={m.mode}>{m.label}</option>)}</select></td></tr>
            <tr><th scope="row" title="What the finds are ranked on (and what the guided searches climb or evolve on)">Rank on</th><td>
              <select value={rankBy} onChange={(e) => setRankBy(e.target.value as RankBy)}>
                {(Object.keys(RANK_TEXT) as RankBy[]).map((k) => <option key={k} value={k}>{RANK_TEXT[k]}</option>)}</select></td></tr>
            <tr><th scope="row" title="Cuts only sort the results: a find that fails one is still shown, below the ones that pass, with a badge saying which cut it failed.">Cuts</th><td>
              <label className="chip-check"><input type="checkbox" checked={useMinTrades} onChange={() => setUseMinTrades(!useMinTrades)} />Min trades</label>
              {useMinTrades && <input type="number" min={1} max={5000} value={minTrades}
                onChange={(e) => setMinTrades(Number(e.target.value))} className="num-input" aria-label="Min trades" />}
              <label className="chip-check"><input type="checkbox" checked={useMaxDd} onChange={() => setUseMaxDd(!useMaxDd)} />Max drawdown</label>
              {useMaxDd && <><input type="number" min={0} value={maxDd} aria-label="Max drawdown"
                onChange={(e) => setMaxDd(e.target.value)} className="num-input" placeholder="none" /> R</>}
              <span className="muted small"> finds that fail a cut are listed after the ones that pass, with a badge</span></td></tr>
            <tr><th scope="row" title={algorithm === "random"
              ? "Combinations are tried in a shuffled order, each once. Leave empty to try every one (can take hours; pause, resume or stop at any time)."
              : "How many different candidates the search may evaluate. Leave empty to run until it stops by itself."}>
              {algorithm === "random" ? "Max combinations" : "Budget"}</th><td>
              {/* min 0 so the arrows step 3000 -> 3500 (with min 1 the browser stepped 1, 501, ... 3501) */}
              <input type="number" min={0} step={500} value={maxComb}
                placeholder={algorithm === "random" ? "all" : "until it stops"} onChange={(e) => setMaxComb(e.target.value)} className="num-input wide" />
              <span className="muted small"> {algorithm === "random" ? "empty = every combination" : "candidates to evaluate; empty = until it stops"}</span></td></tr>
            <tr><th scope="row" title="Processes caching triggers side by side. More = faster caching, more memory (each holds a copy of the candles). This PC has plenty of cores; 4 is a good start.">Workers</th><td>
              <input type="number" min={1} max={16} value={workers} onChange={(e) => setWorkers(Math.max(1, Math.min(16, Number(e.target.value) || 1)))} className="num-input" />
              <label className="small" title="Searches within a day use the same snapshot of the history, so triggers already cached are reused instead of worked out again. Untick to use the newest candles (everything is cached again).">
                {" "}<input type="checkbox" checked={reuseHistory} onChange={(e) => setReuseHistory(e.target.checked)} /> reuse saved history (up to a day old)</label></td></tr>
            <tr><th scope="row" title="After the search, run the same search on rolling folds: pick the best on each fold's design period, then see how that pick did on the NEXT period, which it never saw. What using the finder for real would have earned. Needs history longer than design + test.">Walk-forward</th><td>
              <label className="small"><input type="checkbox" checked={walkForward} onChange={(e) => setWalkForward(e.target.checked)} /> after the search</label>
              {walkForward && <span className="small"> design{" "}
                <input type="number" min={7} max={3000} value={wfDesign} className="num-input" onChange={(e) => setWfDesign(Math.max(7, Number(e.target.value) || 730))} /> days, then test{" "}
                <input type="number" min={3} max={1500} value={wfTest} className="num-input" onChange={(e) => setWfTest(Math.max(3, Number(e.target.value) || 182))} /> days, stepping by the test length
                <span className="muted"> (set the window to "all" or long enough for several folds)</span></span>}</td></tr>
            <tr><th scope="row" title="After the search, work out the same trades again with no spread (every fill at the mid price) and compare: how much R per trade costs take on each timeframe, and how the best finds would do without them. Caches everything twice, so it takes about twice as long.">Cost check</th><td>
              <label className="small"><input type="checkbox" checked={costCheck} onChange={(e) => setCostCheck(e.target.checked)} /> also score with no spread</label></td></tr>
            <tr><th scope="row" title="Before searching, drop triggers that fire on (almost) the same candles as an earlier one, and filters that pass and fail together with an earlier one: fewer, more different combinations. Measured on the design data only. 100 = exact duplicates only; 0 = keep everything.">Drop duplicates</th><td>
              <input type="number" min={0} max={100} step={1} value={similarity} className="num-input"
                     onChange={(e) => setSimilarity(Math.max(0, Math.min(100, Number(e.target.value) || 0)))} />
              <span className="muted small"> % alike or more (0 = off)</span></td></tr>
            <tr><th scope="row" title="How many of the best finds to list (it keeps the best 200 while searching). More takes a few seconds longer at the end.">Show</th><td>
              <select value={show} onChange={(e) => setShow(Number(e.target.value))}>
                {SHOW_CHOICES.map((n) => <option key={n} value={n}>{n === 200 ? "200 (all it keeps)" : n}</option>)}</select>
              <span className="muted small"> best finds</span></td></tr>
          </tbody>
        </table>
        {(triggerSet === "custom" || filterSet === "custom" || (exitSignals !== "off" && exitSet === "custom")) && (
          <SelectionEditor value={selection} onChange={setSelection}
            show={[...(triggerSet === "custom" ? ["triggers" as const] : []), ...(filterSet === "custom" ? ["filters" as const] : []),
                   ...(exitSignals !== "off" && exitSet === "custom" ? ["exits" as const] : [])]} />)}
        <div className="row-end">
          <button className="small-btn primary" onClick={start}
                  disabled={running || !stops.length || !targets.length || !tfs.length || (pairs !== null && !pairs.length)}>
            {running ? "Searching…" : res ? "Search again" : "Find strategies"}</button>
        </div>
      </fieldset>

      {!!runs?.runs.length && status?.state !== "running" && (
        <p className="small finder-runs">
          <label title="Every finished search is saved to disk, so its results survive a restart">Past runs{" "}
            <select value={pickRun} onChange={(e) => setPickRun(e.target.value)}>
              {runs.runs.map((r) => <option key={r.id} value={r.id}>{runLabel(r)}</option>)}
            </select></label>{" "}
          <button className="small-btn" onClick={loadRun} disabled={!pickRun || pickRun === status?.run?.id || !!status?.tuning}>
            {pickRun && pickRun === status?.run?.id ? "Shown" : "Show"}</button>
          <span className="muted"> kept {runs.keep_days} days (the newest {runs.keep_newest} always stay)</span>
        </p>)}

      {running && (
        <div className="finder-progress" role="status">
          <div className="progress-line">
            <progress value={p?.stage === "searching" ? (p?.done ?? 0) : p?.done ?? 0}
                      max={(p?.total || 1)} />
            <span className="progress-pct">{p?.total ? `${Math.round((100 * (p?.done ?? 0)) / p.total)}%` : ""}</span>
          </div>
          <p className="small">{paused ? (status?.running_now ? "Paused (saved: it can be resumed after a restart). "
                                                 : `A paused search was saved${status?.saved_at ? ` (${status.saved_at.replace("T", " ")})` : ""}: resume it, or stop to see what it has so far. `)
                                     : ""}{describe(p)}</p>
          {status?.resources && <ResourceLine r={status.resources} />}
          <span className="row-end">
            {paused ? <>
                        <label className="small" title="Carry on with this many workers: fewer use less of the PC's CPU (the trades are shared read-only, so memory changes little)">
                          with <input type="number" min={1} max={16} value={workers} className="num-input"
                                      onChange={(e) => setWorkers(Math.max(1, Math.min(16, Number(e.target.value) || 1)))} /> workers</label>{" "}
                        <button className="small-btn primary" onClick={() => control("resume")}>Resume</button></>
                    : <button className="small-btn" onClick={() => control("pause")}>Pause</button>}
            <button className="small-btn" onClick={() => control("stop")} disabled={stopping}
              title="Stop now and rank what has been tried so far (while still caching: the triggers cached so far)">
              {stopping ? "Stopping…" : "Stop and show results"}</button>
          </span>
        </div>
      )}
      {!running && p?.stage === "stopped" && p.note && <p className="muted small">Stopped: {p.note}.</p>}
      {status?.error && <p className="banner small">{status.error}</p>}
      {res && (!running || (paused && !!status?.run)) && (
        <>
          {status?.run && <p className="muted small">
            {paused ? "Under the paused search: the run" : "The run"} that finished {fmtWhen(status.run.finished_at)}
            {status.run.from_disk ? ", loaded from disk." : ", saved to disk."}</p>}
          {res.algorithm && res.algorithm !== "random"
            ? <p className="small"><strong>{res.algorithm === "local" ? "Local search" : "Genetic algorithm"}</strong>, ranked on{" "}
                {res.rank_text}: {res.evaluated?.toLocaleString()} candidates evaluated of {res.combinations?.toLocaleString()} possible
                {res.stopped_early ? " (stopped early)" : res.capped ? " (your budget)" : " (it stopped by itself)"};{" "}
                {res.ranked.toLocaleString()} passed your cuts.
                {res.algorithm === "local" ? ` ${res.restarts} starts, ${res.optima} local optima.` : ""}
                {res.algorithm === "genetic" && res.generations?.length
                  ? ` ${res.generations.length} generations; best on the search slice went ${fmtFit(res.generations[0].best, res.rank_by)} → ` +
                    `${fmtFit(res.generations[res.generations.length - 1].best, res.rank_by)}.` : ""}
                {" "}Search slice before {res.validation_cutoff ? new Date(res.validation_cutoff).toLocaleDateString() : "–"},
                validation to {res.cutoff ? new Date(res.cutoff).toLocaleDateString() : "–"}, <strong>test</strong> after it (unseen).
                Search/test correlation: <strong>{res.design_test_correlation ?? "–"}</strong>.</p>
            : <>
          <p className="small">Tried {res.tried.toLocaleString()} of {res.combinations?.toLocaleString() ?? "?"} possible combinations
            {res.stopped_early ? " (stopped early)" : ""}{res.capped ? " (your limit)" : " (all of them)"};{" "}
            {res.ranked.toLocaleString()} passed your cuts{res.rank_text ? `, ranked on ${res.rank_text}` : ""}.
            {res.partial_triggers ? ` Stopped while caching: ranked with the ${res.partial_triggers} trigger${res.partial_triggers === 1 ? "" : "s"} cached so far.` : ""}
            {res.span ? ` History used: ${new Date(res.span[0]).toLocaleDateString()} to ${new Date(res.span[1]).toLocaleDateString()}.` : ""}
            {" "}Ranked on history before{" "}
            {res.cutoff ? new Date(res.cutoff).toLocaleDateString() : "–"} (<strong>design</strong>); <strong>test</strong> is
            after it, unseen while choosing. Design/test correlation: <strong>{res.design_test_correlation ?? "–"}</strong>.</p>
            </>}
          {res.deduped && (res.deduped.triggers.length + res.deduped.filters.length) > 0 && <DedupeReport d={res.deduped} />}
          {res.best.length === 0 && <p className="muted">Nothing passed the cuts. Turn a cut off, or loosen it.</p>}
          {res.best.length > 0 && (<>
          <p className="small muted finds-sort">{res.best.length} finds · click a heading to sort
            {sort.key !== "rank" && <> · <button className="link small" onClick={() => setSort({ key: "rank", desc: true })}>back to the finder's order</button></>}</p>
          {(sort.key === "test" || sort.key === "validation" && !guidedRes) && (
            <p className="banner small">Sorted by the test column: picking finds by it turns the test into design data, so it
              stops being unseen. Use it to look, not to choose. Choose on design (or validation), then check test.</p>)}
          {sort.key === "validation" && guidedRes && (
            <p className="muted small">Validation is what the finalists were ranked on; test stays the unseen check.</p>)}
          <table className="track-record finds">
            <thead><tr><th>{head("rank", "#", "The finder's own order")}</th><th>{head("name", "Name")}</th><th>Triggers</th>
              <th className="num">{head("design", guidedRes ? "Search (oldest)" : "Design (older 70%)")}</th>
              {guidedRes && <th className="num">{head("validation", "Validation", "Finalists are ranked on this slice")}</th>}
              <th className="num">{head("test", "Test (unseen)")}</th>
              <th className="num">{head("dsr", "Real? (DSR)", "Deflated Sharpe ratio: the chance this find's Sharpe is real, allowing for how many candidates it was picked from (Bailey and Lopez de Prado, 2014). Around 95% or more is convincing.")}</th>
              {res.rank_by && res.rank_by !== "mean" && <th className="num" title={`Ranked on ${res.rank_text}`}>{
                { lower: "Low end", sharpe: "Sharpe", win_rate: "Win rate", mean: "" }[res.rank_by]}</th>}
              <th className="num">{head("won", "Won")}</th><th className="num">{head("drawdown", "Drawdown")}</th><th /></tr></thead>
            <tbody>{sortFinds(res.best, sort.key, sort.desc).map((f) => {
              const d = f.details ?? {};
              const isOpen = open === f.name;
              return [
                <tr key={f.name} className={isOpen ? "open" : undefined}>
                  <td><button className="link fold" aria-expanded={isOpen} aria-label="Details"
                    onClick={() => setOpen(isOpen ? null : f.name)}>{isOpen ? "▾" : "▸"}</button></td>
                  <th scope="row">{f.name}
                    {(f.cuts_failed ?? []).map((c) => (
                      <span key={c} className={`pill ${c.startsWith("drawdown") ? "bad" : "warn"} cut-badge`} title="Failed this cut: listed after the finds that pass">
                        {c}</span>))}</th>
                  <td className="small">{(f.triggers ?? [f.trigger]).join(" + ")}
                    <span className="muted"> · {f.filters.length} filter{f.filters.length === 1 ? "" : "s"}
                    {f.exit_signal_name ? ` · exit: ${f.exit_signal_name}` : ""}</span></td>
                  <td className="num">{r2(f.design.expectancy_r)} <span className="muted small">{f.design.trades}</span></td>
                  {guidedRes && <td className={`num ${(f.validation?.expectancy_r ?? -1) > 0 ? "good-text" : ""}`}>
                    {r2(f.validation?.expectancy_r)} <span className="muted small">{f.validation?.trades ?? 0}</span></td>}
                  <td className={`num ${(f.test.expectancy_r ?? -1) > 0 ? "good-text" : ""}`}>{r2(f.test.expectancy_r)}{" "}
                    <span className="muted small">{f.test.trades}</span></td>
                  <td className={`num ${(f.deflated?.dsr ?? 0) >= 0.95 ? "good-text" : ""}`}>{f.deflated ? pct(f.deflated.dsr) : "–"}</td>
                  {res.rank_by && res.rank_by !== "mean" && <td className="num">{fit(f.design, res.rank_by)}
                    <span className="muted small"> / {fit(f.test, res.rank_by)}</span></td>}
                  <td className="num">{pct(d.win_rate)}</td>
                  <td className="num">{f.design.max_drawdown_r != null ? `${f.design.max_drawdown_r.toFixed(1)}R` : "–"}</td>
                  <td className="row-actions">
                    {saved[f.name] ? <span className="muted small">{saved[f.name]}</span>
                       : <button className="small-btn save" onClick={() => save(f)}>Save</button>}
                    {f.tuned && !f.tuned.changed && <span className="muted small" title="No one-step change scored better on the older data">
                      {(f.tuned as { error?: string }).error ? "tuning failed" : "already at its best"}</span>}</td>
                </tr>,
                f.tuned && f.tuned.changed && (
                  <tr key={f.name + "-t"} className="tuned-row">
                    <td /><td className="small muted">tuned</td>
                    <td className="small">{f.tuned.when.join(" + ")}</td>
                    <td className="num">{r2(f.tuned.design.expectancy_r)} <span className="muted small">{f.tuned.design.trades}</span></td>
                    {guidedRes && <td />}
                    <td className={`num ${(f.tuned.test.expectancy_r ?? -1) > 0 ? "good-text" : ""}`}>{r2(f.tuned.test.expectancy_r)}{" "}
                      <span className="muted small">{f.tuned.test.trades}</span></td>
                    <td />
                    {rankCol && <td />}
                    <td className="num">{pct(f.tuned.details?.win_rate)}</td>
                    <td className="num">{f.tuned.design.max_drawdown_r != null ? `${f.tuned.design.max_drawdown_r.toFixed(1)}R` : "–"}</td>
                    <td>{saved[f.name + " (tuned)"] ? <span className="muted small">{saved[f.name + " (tuned)"]}</span>
                         : <button className="small-btn save" onClick={() => save({ ...f, name: f.name + " (tuned)", strategy: f.tuned!.strategy })}>Save</button>}</td>
                  </tr>
                ),
                isOpen && (
                  <tr key={f.name + "-d"} className="find-details"><td /><td colSpan={nCols - 1}>
                    <dl className="find-dl">
                      <dt>Triggers</dt><dd>{(f.triggers ?? [f.trigger]).join(" + ")}{(f.triggers?.length ?? 1) > 1 ? " (all within 3 candles)" : ""}</dd>
                      <dt>Filters</dt><dd>{f.filter_text?.length ? f.filter_text.join(" · ") : "none"}</dd>
                      <dt>Exits</dt><dd>{f.exit_text}</dd>
                      <dt>All trades</dt><dd>{d.trades?.toLocaleString()} ({d.per_month}/month), {pct(d.win_rate)} won, total {r2(d.total_r)},
                        profit factor {d.profit_factor ?? "–"}</dd>
                      <dt>Wins / losses</dt><dd>average win {r2(d.avg_win_r)}, average loss {r2(d.avg_loss_r)}</dd>
                      <dt>Ranges (95%)</dt><dd>{guidedRes ? "search" : "design"} {r2(f.design.range?.[0])} to {r2(f.design.range?.[1])};{" "}
                        {f.validation ? `validation ${r2(f.validation.range?.[0])} to ${r2(f.validation.range?.[1])}; ` : ""}test {r2(f.test.range?.[0])} to {r2(f.test.range?.[1])}</dd>
                      <dt>Is it real?</dt><dd>{f.deflated
                        ? <>Sharpe {f.deflated.sr.toFixed(3)} per trade over {f.deflated.trades.toLocaleString()} {guidedRes ? "search-slice" : "design"} trades.
                            Chance it's above zero: <strong>{pct(f.deflated.psr)}</strong> (PSR). But it was picked from{" "}
                            {f.deflated.trials.toLocaleString()} candidates, and luck alone would give a best of about{" "}
                            {f.deflated.sr0.toFixed(3)}; chance it beats that: <strong>{pct(f.deflated.dsr)}</strong> (deflated Sharpe).
                            {f.deflated.dsr >= 0.95 ? " Convincing." : f.deflated.dsr >= 0.5 ? " Not convincing yet." : " Most likely luck."}
                            {" "}Skew {f.deflated.skew}, kurtosis {f.deflated.kurtosis} (3 = normal; fatter tails lower the score).</>
                        : "too few trades to judge"}</dd>
                      <dt>Pairs</dt><dd>{d.pairs} traded; {d.pairs_in_profit} of {d.pairs_rated} (with 5+ trades) in profit
                        {d.best_pair ? `; best ${d.best_pair[0]} ${r2(d.best_pair[1])}, worst ${d.worst_pair?.[0]} ${r2(d.worst_pair?.[1])}` : ""}</dd>
                      <dt>By timeframe</dt><dd>{Object.entries(d.by_timeframe ?? {}).map(([tf, v]) =>
                        `${tf}: ${r2(v.expectancy_r)} over ${v.trades}`).join(" · ") || "–"}</dd>
                      {d.by_pair && d.by_pair.top.length > 0 && <>
                        <dt>Best pairs</dt><dd>{d.by_pair.top.map((x) => pairText(x)).join(" · ")}</dd>
                        {d.by_pair.bottom.length > 0 && <><dt>Worst pairs</dt><dd>{d.by_pair.bottom.map((x) => pairText(x)).join(" · ")}</dd></>}
                      </>}
                      {f.tuned && <>
                        <dt>Tuning</dt><dd>{f.tuned.changed
                          ? <>{f.tuned.steps.join("; ")}. One step either side averages {fmtFit(f.tuned.neighbours_r, f.tuned.rank_by)} on design data
                              against {fmtFit(f.tuned.best, f.tuned.rank_by)} at the tuned settings
                              ({(f.tuned.neighbours_r ?? -9) >= (f.tuned.best ?? 0) - 0.5 * Math.abs((f.tuned.best ?? 0) - (f.tuned.start ?? 0)) - 0.02
                                ? "a broad hill: good sign" : "a sharp peak: be wary"}).</>
                          : "the standard settings were already best on design data"} {f.tuned.tried} settings tried.</dd>
                      </>}
                      <dt>Period</dt><dd>{d.first ? new Date(d.first).toLocaleDateString() : "–"} to {d.last ? new Date(d.last).toLocaleDateString() : "–"}</dd>
                    </dl>
                  </td></tr>
                ),
              ];
            })}</tbody>
          </table></>)}
          <p className="muted small">{res.how}</p>
          {res.walk_forward && <WalkForwardTable wf={res.walk_forward} />}
          {res.cost_check && <CostCheckTable cc={res.cost_check} />}
        </>
      )}
      <NullTestBox settings={searchBody} finderBusy={running} />
    </div>
  );
}

type CostCheck = { stopped?: boolean; by_timeframe?: Record<string, { r_per_trade: number; trades: number }>;
  finds?: { name: string; design_r: number | null; test_r: number | null; design_r_free: number | null; test_r_free: number | null }[] };

/** Kept #114: what the spread takes, per timeframe, and the best finds with no costs at all. */
function CostCheckTable({ cc }: { cc: CostCheck }) {
  const r2 = (x: number | null | undefined) => (x == null ? "–" : `${x >= 0 ? "+" : ""}${x.toFixed(2)}R`);
  if (cc.stopped) return <p className="muted small">Cost check: stopped before it finished.</p>;
  const tfs = Object.entries(cc.by_timeframe ?? {});
  return (
    <div className="cost-check">
      <h5>Cost check <span className="muted small">the same trades with no spread (mid prices)</span></h5>
      {tfs.length > 0 && <p className="small">Costs take, per trade:{" "}
        {tfs.map(([tf, v], i) => <span key={tf}>{i > 0 && " · "}<strong>{tf}</strong> {v.r_per_trade.toFixed(2)}R</span>)}
        <span className="muted"> (every trigger and exit, {tfs.reduce((a, [, v]) => a + v.trades, 0).toLocaleString()} trades).
        An edge smaller than this is eaten by costs; it shrinks on longer timeframes because stops are wider.</span></p>}
      {(cc.finds?.length ?? 0) > 0 && (
        <table className="trade-table">
          <thead><tr><th>Find</th><th className="num">Design R</th><th className="num">no costs</th>
            <th className="num">Test R</th><th className="num">no costs</th></tr></thead>
          <tbody>{cc.finds!.map((f) => (
            <tr key={f.name}><td>{f.name}</td><td className="num">{r2(f.design_r)}</td><td className="num muted">{r2(f.design_r_free)}</td>
              <td className="num">{r2(f.test_r)}</td><td className="num muted">{r2(f.test_r_free)}</td></tr>))}</tbody>
        </table>)}
    </div>
  );
}

type WFFold = { fold: number; design_from: string; test_from: string; test_to: string; tried: number; find?: string;
                design?: { trades: number; expectancy_r: number | null }; test?: { trades: number; expectancy_r: number | null } };
type WalkForward = { folds: WFFold[]; design_days?: number; test_days?: number; stopped?: boolean;
  summary: { folds: number; with_trades: number; test_r_per_trade: number; test_r_mean_of_folds: number;
             design_r_mean_of_folds: number; test_positive_share: number; test_trades: number;
             same_find_most_folds: number; verdict: string } | null };

/** Kept #113: each fold's best find (chosen on its design period) and how it did on the next, unseen period. */
function WalkForwardTable({ wf }: { wf: WalkForward }) {
  const r2 = (x: number | null | undefined) => (x == null ? "–" : `${x >= 0 ? "+" : ""}${x.toFixed(2)}R`);
  const d = (t: string) => new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "2-digit" });
  const s = wf.summary;
  if (wf.stopped) return <p className="muted small">Walk-forward: stopped before it finished.</p>;
  if (!wf.folds.length) return <p className="muted small">Walk-forward: not enough history for one fold of{" "}
    {wf.design_days} + {wf.test_days} days. Use a longer window (or shorter folds).</p>;
  return (
    <div className="walk-forward">
      <h5>Walk-forward <span className="muted small">pick on {wf.design_days} days, trade the next {wf.test_days}, roll on</span></h5>
      {s && <p className={`small ${s.verdict.startsWith("holds") ? "good-text" : ""}`}>
        <strong>{s.verdict}.</strong> Unseen test periods: {r2(s.test_r_per_trade)} per trade over {s.test_trades} trades;
        positive in {Math.round(s.test_positive_share * 100)}% of {s.with_trades} folds (design said {r2(s.design_r_mean_of_folds)} on
        average). The same find won {s.same_find_most_folds} of {s.folds} folds.</p>}
      <table className="trade-table">
        <thead><tr><th>Fold</th><th>Design from</th><th>Test</th><th>Best on design</th>
          <th className="num">Design R</th><th className="num">Test R</th></tr></thead>
        <tbody>{wf.folds.map((f) => (
          <tr key={f.fold}><td>{f.fold}</td><td>{d(f.design_from)}</td><td>{d(f.test_from)} to {d(f.test_to)}</td>
            <td className="small">{f.find ?? "–"}</td>
            <td className="num">{r2(f.design?.expectancy_r)} <span className="muted small">{f.design?.trades ?? ""}</span></td>
            <td className={`num ${(f.test?.expectancy_r ?? -1) > 0 ? "good-text" : ""}`}>{r2(f.test?.expectancy_r)}{" "}
              <span className="muted small">{f.test?.trades ?? ""}</span></td></tr>))}</tbody>
      </table>
    </div>
  );
}

type NullRun = { seed: number; tried?: number; name?: string; design_r?: number | null; test_r?: number | null;
                 design_trades?: number; test_trades?: number; dsr?: number | null; correlation?: number | null };
type Dist = { median: number | null; p90: number | null; p95: number | null; max: number | null };
type NullStatus = { state: string; error: string | null;
  progress: { run?: number; runs?: number; stage?: string; done?: number; total?: number; note?: string };
  result: { method: string; runs: NullRun[]; finished?: boolean; stopped?: boolean; elapsed_s?: number;
            summary: { runs: number; design: Dist; test: Dist; dsr_95_share: number | null;
                       real?: { name?: string; design_r: number; test_r: number | null; design_beats: number;
                                test_beats: number | null } } | null } | null };

/** Kept #112: the same search, with the same settings, on prices that can't be predicted, many times. The best
 *  find on random data each time is the luck line a real find has to clearly beat. */
function NullTestBox({ settings, finderBusy }: { settings: () => object; finderBusy: boolean }) {
  const [st, setSt] = useState<NullStatus | null>(null);
  const [runs, setRuns] = useState(10);
  const [method, setMethod] = useState<"flip" | "shuffle">("flip");
  const [err, setErr] = useState<string | null>(null);
  const poll = () => fetch("/api/plugins/backtest/null-test/status").then((r) => r.json()).then(setSt).catch(() => {});
  useEffect(() => { poll(); }, []);
  useEffect(() => {
    if (st?.state !== "running") return;
    const id = setInterval(poll, 1500);
    return () => clearInterval(id);
  }, [st?.state]);
  const start = () => {
    setErr(null);
    fetch("/api/plugins/backtest/null-test/start", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...settings(), runs, method }) })
      .then(async (r) => { const d = await r.json(); if (!r.ok) setErr(d.detail ?? r.statusText); else setSt(d); });
  };
  const stop = () => fetch("/api/plugins/backtest/null-test/stop", { method: "POST" }).then((r) => r.json()).then(setSt);
  const running = st?.state === "running";
  const res = st?.result, sum = res?.summary, p = st?.progress;
  const r2 = (x: number | null | undefined) => (x == null ? "–" : `${x >= 0 ? "+" : ""}${x.toFixed(2)}R`);
  const pc = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(x * 100)}%`);
  return (
    <details className="null-test" open={running || !!res}>
      <summary><strong>Null test</strong> <span className="muted small">how good does the best find look on random
        prices?</span></summary>
      <p className="muted small">Runs this exact search (the settings above) on prices with no edge:{" "}
        <strong>flip</strong> keeps every real candle in place but flips its direction at random (sizes, sessions and
        spreads stay real); <strong>shuffle</strong> puts the candles in a random order. Whatever the finder "finds"
        there is luck, so the best of each run shows how good luck looks. A real find has to clearly beat it.
        Each run takes about as long as one search.</p>
      <div className="row">
        <label>Runs <input type="number" min={1} max={200} value={runs} disabled={running}
                           onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))} style={{ width: "4.5em" }} /></label>
        <label>Random prices{" "}
          <select value={method} disabled={running} onChange={(e) => setMethod(e.target.value as "flip" | "shuffle")}>
            <option value="flip">flip (recommended)</option><option value="shuffle">shuffle</option>
          </select></label>
        {running ? <button onClick={stop}>Stop</button>
          : <button className="primary" disabled={finderBusy} onClick={start}
                    title={finderBusy ? "Wait for the finder to finish: they share the workers" : undefined}>Run the null test</button>}
      </div>
      {err && <p className="banner" role="alert">{err}</p>}
      {st?.error && <p className="banner" role="alert">{st.error}</p>}
      {running && <p className="muted small">Run {p?.run ?? 0} of {p?.runs ?? runs}: {p?.stage ?? "starting"}
        {p?.total ? ` ${p.done ?? 0} / ${p.total}` : ""}{p?.note ? ` (${p.note})` : ""}</p>}
      {sum && (
        <>
          <table className="trade-table">
            <thead><tr><th>Best find on random prices ({sum.runs} run{sum.runs === 1 ? "" : "s"}, {res?.method})</th>
              <th className="num">median</th><th className="num">90%</th><th className="num">95%</th><th className="num">best</th></tr></thead>
            <tbody>
              <tr><td>Design R per trade (what it was picked on)</td><td className="num">{r2(sum.design.median)}</td>
                <td className="num">{r2(sum.design.p90)}</td><td className="num">{r2(sum.design.p95)}</td><td className="num">{r2(sum.design.max)}</td></tr>
              <tr><td>Test R per trade (unseen)</td><td className="num">{r2(sum.test.median)}</td>
                <td className="num">{r2(sum.test.p90)}</td><td className="num">{r2(sum.test.p95)}</td><td className="num">{r2(sum.test.max)}</td></tr>
            </tbody>
          </table>
          <p className="small">
            Luck line: on prices with no edge the best find still shows about <strong>{r2(sum.design.median)}</strong> per
            trade on design data (1 run in 10 reaches {r2(sum.design.p90)}). {sum.dsr_95_share != null &&
              <>Random best finds rated 95%+ "real" by the deflated Sharpe: {pc(sum.dsr_95_share)}.</>}
          </p>
          {sum.real ? (
            <p className={`small ${sum.real.design_beats >= 0.95 && (sum.real.test_beats ?? 0) >= 0.9 ? "good-text" : ""}`}>
              Your last real search's best find ({sum.real.name}): design {r2(sum.real.design_r)}, test {r2(sum.real.test_r)}.
              It beats {pc(sum.real.design_beats)} of the random runs on design data and {pc(sum.real.test_beats)} on test.{" "}
              {sum.real.design_beats >= 0.95 && (sum.real.test_beats ?? 0) >= 0.9
                ? "That's well above luck: worth a closer look (walk-forward next)."
                : "That's within what luck produces: don't trust it yet."}
            </p>
          ) : <p className="muted small">Run a real search with the same settings to place its best find against this line.</p>}
          <details><summary className="small">Every run</summary>
            <table className="trade-table">
              <thead><tr><th>Run</th><th>Best find</th><th className="num">Design R</th><th className="num">Test R</th>
                <th className="num">Real? (DSR)</th><th className="num">Design/test corr.</th><th className="num">Tried</th></tr></thead>
              <tbody>{res?.runs.map((r, i) => (
                <tr key={r.seed}><td>{i + 1}</td><td>{r.name ?? "–"}</td>
                  <td className="num">{r2(r.design_r)} <span className="muted small">{r.design_trades ?? ""}</span></td>
                  <td className="num">{r2(r.test_r)} <span className="muted small">{r.test_trades ?? ""}</span></td>
                  <td className="num">{pc(r.dsr)}</td><td className="num">{r.correlation ?? "–"}</td><td className="num">{r.tried ?? "–"}</td></tr>
              ))}</tbody>
            </table>
          </details>
          {res?.stopped && <p className="muted small">Stopped early: {res.runs.length} run(s) so far.</p>}
        </>
      )}
    </details>
  );
}
