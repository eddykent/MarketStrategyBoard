import { useEffect, useState } from "react";
import { api, type StrategyFile } from "../api";
import { MetricGroups, OverTimeCharts, type Metrics, type OverTime } from "./BacktestMetrics";
import { RowsTable, type Column } from "./RowsTable";

// The paid add-on's backtest and strategy finder. The free app only displays what the add-on returns.

const r2 = (v: number | null | undefined, unit = "R") =>
  v == null ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(2)}${unit}`;
const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);

interface Backtest {
  trades: number; summary?: string; win_rate?: number; expectancy_r?: number; total_r?: number;
  profit_factor?: number | null; max_drawdown_r?: number; longest_losing_streak?: number; start?: string; end?: string;
  money?: { start: number; end: number; risk_percent: number; max_drawdown_pct: number };
  equity?: { time: string[]; r: number[]; money: number[]; drawdown_r: number[] };
  monthly?: OverTime["monthly"]; rolling?: OverTime["rolling"]; metrics?: Metrics;
  by_timeframe?: { key: string; trades: number; total_r: number; win_rate: number }[];
  limitations?: string; stop_mode?: string; stop_mode_label?: string; trades_list?: Trade[]; trades_listed_of?: number;
  instruments?: string[]; timeframes?: string[];
}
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

/** A full backtest of one saved strategy: headline stats, winning and losing over time, every metric, by timeframe. */
export function BacktestPanel({ strategyId }: { strategyId: string }) {
  const [data, setData] = useState<Backtest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState("");               // "" = the strategy's own stop mode
  const [showTrades, setShowTrades] = useState(false);
  const [inst, setInst] = useState("");               // "" = every instrument (Edward, 2026-11-25: filter and repaint)
  const [tf, setTf] = useState("");
  const [choices, setChoices] = useState<{ instruments: string[]; timeframes: string[] }>({ instruments: [], timeframes: [] });
  const modes = useStopModes();

  const run = (i = inst, t = tf) => {
    setBusy(true); setError(null);
    const q = new URLSearchParams({ strategy: strategyId, ...(mode ? { stop_mode: mode } : {}),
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
      {data && data.trades === 0 && <p className="muted">{data.summary}</p>}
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
type ListSet = "standard" | "all" | "heavy";

interface Progress {
  stage?: string; done?: number; total?: number; trigger?: string; when?: string; timeframe?: string;
  events?: number; exits?: number; filters?: number; combinations?: number; find?: string; tried?: number;
  variants_cached?: number; best?: number | null; note?: string;
  algorithm?: Algorithm; evaluated?: number; restarts?: number; optima?: number; moves?: number;
  generation?: number; stale?: number; patience?: number; rank_by?: RankBy;
}

type Algorithm = "random" | "local" | "genetic";
type RankBy = "mean" | "lower" | "sharpe" | "win_rate";
type ExitSet = "triggers" | "all" | "heavy";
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
  return `Caching ${p.trigger} (${p.when}) on ${p.timeframe}: ${p.events?.toLocaleString()} trades found so far, ` +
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
              restarts?: number; optima?: number; partial_triggers?: number | null } | null;
    saved_at?: string | null; running_now?: boolean; tuning?: string | null;
    tune_progress?: { tried?: number; best?: number } | null } | null>(null);
  const [algorithm, setAlgorithm] = useState<Algorithm>("random");
  const [rankBy, setRankBy] = useState<RankBy>("mean");
  const [exitSet, setExitSet] = useState<ExitSet>("triggers");
  const [exitCounts, setExitCounts] = useState<Record<ExitSet, number> | null>(null);
  const [triggerSet, setTriggerSet] = useState<ListSet>("standard");
  const [filterSet, setFilterSet] = useState<ListSet>("all");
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
  const [open, setOpen] = useState<string | null>(null);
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
  useEffect(() => {
    if (status?.state !== "running" && status?.state !== "paused" && !status?.tuning) return;
    const id = setInterval(poll, 1000);
    return () => clearInterval(id);
  }, [status?.state, status?.tuning]);

  const start = () => fetch("/api/plugins/backtest/finder/start", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ risk, stops, targets, timeframes: tfs, min_trades: useMinTrades ? minTrades : 0,
                           max_drawdown_r: !useMaxDd || maxDd === "" ? null : Number(maxDd), top: 10,
                           window_days: windowDays || null, max_triggers: maxTriggers, max_filters: maxFilters,
                           exit_signals: exitSignals, exit_set: exitSet, stop_mode: stopMode,
                           trigger_set: triggerSet, filter_set: filterSet,
                           max_combinations: maxComb.trim() === "" ? null : Math.max(1, Number(maxComb)),
                           algorithm, rank_by: rankBy, population, patience,
                           pairs: pairs ?? [], tune: 0 }) })
    .then((r) => r.json()).then(setStatus);
  const control = (action: "pause" | "resume" | "stop") =>
    fetch(`/api/plugins/backtest/finder/${action}`, { method: "POST" }).then((r) => r.json()).then(setStatus);
  // tuning is a button on each result now (Edward, 2026-11-25), not a setting before the search
  const tuneFind = (name: string) => fetch("/api/plugins/backtest/finder/tune", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) })
    .then((r) => r.json()).then(setStatus);

  const save = (f: Find) => api.saveStrategy({ strategy: f.strategy, keep_both: true })
    .then((s) => { setSaved({ ...saved, [f.name]: `saved as "${s.name}" (off)` }); onSaved(); })
    .catch((e: Error) => setSaved({ ...saved, [f.name]: e.message }));

  const paused = status?.state === "paused";
  const running = status?.state === "running" || paused;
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
                  onChange={() => setStops(toggle(stops, v))} />{v} ATR</label>))}</td></tr>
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
              </select></td></tr>
            <tr><th scope="row" title="Filters: states like 'close above EMA(50)' or 'RSI below 70', on the same timeframe and the next one up. Cheap to cache.">Filters</th><td>
              up to <select value={maxFilters} onChange={(e) => setMaxFilters(Number(e.target.value))}>
                {[0, 1, 2, 3, 4, 5, 6].map((v) => <option key={v} value={v}>{v}</option>)}</select>{" "}
              from <select value={filterSet} onChange={(e) => setFilterSet(e.target.value as ListSet)}>
                <option value="standard">the standard list{setCounts ? ` (${setCounts.filters.standard})` : ""}</option>
                <option value="all">every indicator{setCounts ? ` (${setCounts.filters.all})` : ""}</option>
                <option value="heavy">every indicator + slow ones{setCounts ? ` (${setCounts.filters.heavy})` : ""}</option>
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
          </tbody>
        </table>
        <div className="row-end">
          <button className="small-btn primary" onClick={start}
                  disabled={running || !stops.length || !targets.length || !tfs.length || (pairs !== null && !pairs.length)}>
            {running ? "Searching…" : res ? "Search again" : "Find strategies"}</button>
        </div>
      </fieldset>

      {running && (
        <div className="finder-progress" role="status">
          <div className="progress-line">
            <progress value={p?.stage === "searching" ? (p?.done ?? 0) : p?.done ?? 0}
                      max={(p?.total || 1)} />
            <span className="pct">{p?.total ? `${Math.round((100 * (p?.done ?? 0)) / p.total)}%` : ""}</span>
          </div>
          <p className="small">{paused ? (status?.running_now ? "Paused (saved: it can be resumed after a restart). "
                                                 : `A paused search was saved${status?.saved_at ? ` (${status.saved_at.replace("T", " ")})` : ""}: resume it, or stop to see what it has so far. `)
                                     : ""}{describe(p)}</p>
          <span className="row-end">
            {paused ? <button className="small-btn primary" onClick={() => control("resume")}>Resume</button>
                    : <button className="small-btn" onClick={() => control("pause")}>Pause</button>}
            <button className="small-btn" onClick={() => control("stop")}
              title="Stop now and rank what has been tried so far (while still caching: the triggers cached so far)">Stop and show results</button>
          </span>
        </div>
      )}
      {status?.error && <p className="banner small">{status.error}</p>}
      {res && !running && (
        <>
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
          {res.best.length === 0 && <p className="muted">Nothing passed the cuts. Turn a cut off, or loosen it.</p>}
          {res.best.length > 0 && (
          <table className="track-record finds">
            <thead><tr><th /><th>Name</th><th>Triggers</th>
              <th className="num">{guidedRes ? "Search (oldest)" : "Design (older 70%)"}</th>
              {guidedRes && <th className="num" title="Finalists are ranked on this slice">Validation</th>}
              <th className="num">Test (unseen)</th>
              <th className="num" title="Deflated Sharpe ratio: the chance this find's Sharpe is real, allowing for how many candidates it was picked from (Bailey and Lopez de Prado, 2014). Around 95% or more is convincing.">Real? (DSR)</th>
              {res.rank_by && res.rank_by !== "mean" && <th className="num" title={`Ranked on ${res.rank_text}`}>{
                { lower: "Low end", sharpe: "Sharpe", win_rate: "Win rate", mean: "" }[res.rank_by]}</th>}
              <th className="num">Won</th><th className="num">Drawdown</th><th /></tr></thead>
            <tbody>{res.best.map((f) => {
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
                    {!f.tuned && <button className="small-btn" disabled={!!status?.tuning}
                      title="Nudge every indicator setting and level in this find, one step at a time, on the older data only"
                      onClick={() => tuneFind(f.name)}>{status?.tuning === f.name
                        ? `Tuning…${status.tune_progress?.tried ? ` ${status.tune_progress.tried}` : ""}` : "Tune"}</button>}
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
          </table>)}
          <p className="muted small">{res.how}</p>
        </>
      )}
    </div>
  );
}
