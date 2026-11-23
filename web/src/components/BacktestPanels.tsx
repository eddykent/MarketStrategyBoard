import { useEffect, useRef, useState } from "react";
import { api, type StrategyFile } from "../api";

// The paid add-on's backtest and strategy finder. The free app only displays what the add-on returns.

const r2 = (v: number | null | undefined, unit = "R") =>
  v == null ? "–" : `${v > 0 ? "+" : ""}${v.toFixed(2)}${unit}`;
const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)}%`);

interface Backtest {
  trades: number; summary?: string; win_rate?: number; expectancy_r?: number; total_r?: number;
  profit_factor?: number | null; max_drawdown_r?: number; longest_losing_streak?: number; start?: string; end?: string;
  money?: { start: number; end: number; risk_percent: number; max_drawdown_pct: number };
  equity?: { time: string[]; r: number[]; money: number[] };
  by_timeframe?: { key: string; trades: number; total_r: number; win_rate: number }[];
  limitations?: string;
}

/** A full backtest of one saved strategy: stats, equity curve, results by timeframe. */
export function BacktestPanel({ strategyId }: { strategyId: string }) {
  const [data, setData] = useState<Backtest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const el = useRef<HTMLDivElement>(null);

  const run = () => {
    setBusy(true); setError(null);
    fetch(`/api/plugins/backtest/backtest?strategy=${encodeURIComponent(strategyId)}`)
      .then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.detail ?? r.statusText); return j; })
      .then(setData).catch((e: Error) => setError(e.message)).finally(() => setBusy(false));
  };

  useEffect(() => {
    if (!data?.equity || !el.current) return;
    const node = el.current;
    import("plotly.js-finance-dist-min").then(({ default: Plotly }) => {
      const cs = getComputedStyle(document.documentElement);
      const c = (n: string) => cs.getPropertyValue(n).trim();
      Plotly.react(node, [
        { type: "scatter", mode: "lines", name: "Equity (R)", x: data.equity!.time, y: data.equity!.r,
          line: { color: c("--buy"), width: 2 } },
      ], { height: 220, margin: { l: 40, r: 10, t: 10, b: 30 }, paper_bgcolor: c("--surface"), plot_bgcolor: c("--surface"),
           font: { color: c("--text"), size: 11 }, showlegend: false,
           xaxis: { gridcolor: c("--border") }, yaxis: { gridcolor: c("--border"), title: { text: "R" } } },
      { displaylogo: false, responsive: true });
    });
  }, [data]);

  return (
    <div className="backtest">
      <div className="row-between">
        <h4>Backtest <span className="muted small">the whole history, this strategy's own exits, after spread</span></h4>
        <button className="small-btn primary" onClick={run} disabled={busy}>{busy ? "Running…" : data ? "Run again" : "Run backtest"}</button>
      </div>
      {error && <p className="banner small">{error} (is the strategy saved?)</p>}
      {data && data.trades === 0 && <p className="muted">{data.summary}</p>}
      {data && data.trades > 0 && (
        <>
          <div className="stat-grid">
            <div><span>Trades</span><strong>{data.trades.toLocaleString()}</strong></div>
            <div><span>Won</span><strong>{pct(data.win_rate)}</strong></div>
            <div><span>Per trade</span><strong>{r2(data.expectancy_r)}</strong></div>
            <div><span>Total</span><strong>{r2(data.total_r)}</strong></div>
            <div><span>Profit factor</span><strong>{data.profit_factor ?? "–"}</strong></div>
            <div><span>Max drawdown</span><strong>{data.max_drawdown_r?.toFixed(1)}R</strong></div>
            <div><span>Worst losing run</span><strong>{data.longest_losing_streak}</strong></div>
            <div><span>Money ({data.money?.risk_percent}% risk)</span>
              <strong>{Math.round(data.money?.start ?? 0).toLocaleString()} → {Math.round(data.money?.end ?? 0).toLocaleString()}</strong></div>
          </div>
          <div ref={el} />
          <table className="track-record">
            <thead><tr><th>Timeframe</th><th className="num">Trades</th><th className="num">Won</th><th className="num">Total</th></tr></thead>
            <tbody>{data.by_timeframe?.map((t) => (
              <tr key={t.key}><th scope="row">{t.key}</th><td className="num">{t.trades}</td><td className="num">{pct(t.win_rate)}</td>
                <td className="num">{r2(t.total_r)}</td></tr>))}</tbody>
          </table>
          <p className="muted small">{data.limitations}</p>
        </>
      )}
    </div>
  );
}

interface Find {
  name: string; trigger: string; filters: number[]; exit: number;
  design: { trades: number; expectancy_r: number | null; win_rate: number | null; max_drawdown_r?: number };
  test: { trades: number; expectancy_r: number | null; win_rate: number | null };
  strategy: StrategyFile;
}

interface Progress {
  stage?: string; done?: number; total?: number; trigger?: string; when?: string; timeframe?: string;
  events?: number; exits?: number; filters?: number;
}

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

/** Words for where the finder has got to: what it's caching, how much so far. */
function describe(p: Progress | undefined): string {
  if (!p || !p.stage || p.stage === "starting") return "Starting: loading the full history…";
  if (p.stage === "searching") return `Searching combinations over ${p.events?.toLocaleString()} cached trades…`;
  const pctDone = p.total ? Math.round((100 * (p.done ?? 0)) / p.total) : 0;
  return `Caching ${p.trigger} (${p.when}) on ${p.timeframe}: ${p.events?.toLocaleString()} trades found so far, ` +
    `each scored with ${p.exits} exit choices and checked against ${p.filters} filters. Step ${p.done}/${p.total} (${pctDone}%).`;
}

/** The strategy finder: risk choices first, then a search that ranks on older data and tests on newer. */
export function FinderPanel({ onSaved }: { onSaved: () => void }) {
  const [status, setStatus] = useState<{ state: string; progress: Progress; error: string | null;
    result: { tried: number; ranked: number; design_test_correlation: number | null; cutoff: string | null;
              best: Find[]; how: string } | null } | null>(null);
  const [presets, setPresets] = useState<Record<Risk, Preset> | null>(null);
  const [risk, setRisk] = useState<Risk>("balanced");
  const [stops, setStops] = useState<number[]>([1, 1.5, 2]);
  const [targets, setTargets] = useState<number[]>([1, 1.5, 2]);
  const [tfs, setTfs] = useState<string[]>(ALL_TFS);
  const [minTrades, setMinTrades] = useState(60);
  const [maxDd, setMaxDd] = useState<string>("60");
  const [n, setN] = useState(300);
  const [saved, setSaved] = useState<Record<string, string>>({});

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
      .then((d) => { setPresets(d.presets); choosePreset("balanced", d.presets); }).catch(() => {});
  }, []);
  useEffect(() => {
    if (status?.state !== "running") return;
    const id = setInterval(poll, 1000);
    return () => clearInterval(id);
  }, [status?.state]);

  const start = () => fetch("/api/plugins/backtest/finder/start", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ risk, stops, targets, timeframes: tfs, min_trades: minTrades,
                           max_drawdown_r: maxDd === "" ? null : Number(maxDd), n }) })
    .then((r) => r.json()).then(setStatus);

  const save = (f: Find) => api.saveStrategy({ strategy: f.strategy, keep_both: true })
    .then((s) => { setSaved({ ...saved, [f.name]: `saved as "${s.name}" (off)` }); onSaved(); })
    .catch((e: Error) => setSaved({ ...saved, [f.name]: e.message }));

  const running = status?.state === "running";
  const res = status?.result;
  const p = status?.progress;
  const combos = stops.length * targets.length;
  return (
    <div className="finder">
      <h4>Strategy finder <span className="muted small">tries trigger + filter + exit combinations</span></h4>

      <fieldset className="finder-opts" disabled={running}>
        <div className="opt-row">
          <span className="opt-label">Risk</span>
          <div className="segmented">
            {(["cautious", "balanced", "bold"] as Risk[]).map((r) => (
              <button key={r} className={risk === r ? "active" : undefined} onClick={() => choosePreset(r)}>
                {r[0].toUpperCase() + r.slice(1)}</button>))}
          </div>
          <span className="muted small">{RISK_TEXT[risk]}</span>
        </div>
        <div className="opt-row">
          <span className="opt-label" title="How far away the stop-loss goes, in ATR (the pair's typical candle size)">Stop losses</span>
          {STOP_CHOICES.map((v) => (
            <label key={v} className="chip-check"><input type="checkbox" checked={stops.includes(v)}
              onChange={() => setStops(toggle(stops, v))} />{v} ATR</label>))}
        </div>
        <div className="opt-row">
          <span className="opt-label" title="Target as a multiple of the stop distance (reward:risk)">Targets</span>
          {TARGET_CHOICES.map((v) => (
            <label key={v} className="chip-check"><input type="checkbox" checked={targets.includes(v)}
              onChange={() => setTargets(toggle(targets, v))} />{v}× risk</label>))}
        </div>
        <div className="opt-row">
          <span className="opt-label">Timeframes</span>
          {ALL_TFS.map((v) => (
            <label key={v} className="chip-check"><input type="checkbox" checked={tfs.includes(v)}
              onChange={() => setTfs(tfs.includes(v) ? tfs.filter((x) => x !== v) : ALL_TFS.filter((x) => x === v || tfs.includes(x)))} />{v}</label>))}
        </div>
        <div className="opt-row">
          <label>Min trades <input type="number" min={10} max={5000} value={minTrades}
            onChange={(e) => setMinTrades(Number(e.target.value))} className="num-input" /></label>
          <label title="Leave empty for no limit">Max drawdown <input type="number" min={0} value={maxDd}
            onChange={(e) => setMaxDd(e.target.value)} className="num-input" placeholder="none" /> R</label>
          <label>Combinations to try <input type="number" min={20} max={2000} step={50} value={n}
            onChange={(e) => setN(Number(e.target.value))} className="num-input" /></label>
          <span className="muted small">{combos} exit choice{combos === 1 ? "" : "s"}</span>
          <button className="small-btn primary" onClick={start} disabled={running || !stops.length || !targets.length || !tfs.length}>
            {running ? "Searching…" : res ? "Search again" : "Find strategies"}</button>
        </div>
      </fieldset>

      {running && (
        <div className="finder-progress" role="status">
          <progress value={p?.stage === "searching" ? 1 : p?.done ?? 0} max={p?.stage === "searching" ? 1 : p?.total || 1} />
          <p className="small">{describe(p)}</p>
        </div>
      )}
      {status?.error && <p className="banner small">{status.error}</p>}
      {res && !running && (
        <>
          <p className="small">Tried {res.tried} combinations; {res.ranked} met your trade and drawdown limits. Ranked on history before{" "}
            {res.cutoff ? new Date(res.cutoff).toLocaleDateString() : "–"} (<strong>design</strong>); <strong>test</strong> is
            after it, unseen while choosing. Design/test correlation: <strong>{res.design_test_correlation ?? "–"}</strong>.</p>
          {res.best.length === 0 && <p className="muted">Nothing met the limits. Try a lower minimum trades or a looser drawdown.</p>}
          {res.best.length > 0 && (
          <table className="track-record">
            <thead><tr><th>Name</th><th>Trigger · filters · exits</th><th className="num">Design</th>
              <th className="num">Drawdown</th><th className="num">Test (unseen)</th><th /></tr></thead>
            <tbody>{res.best.map((f) => (
              <tr key={f.name}>
                <th scope="row">{f.name}</th>
                <td className="small">{f.trigger} · {f.strategy.filters.map((x) => `${x.when} [${x.timeframe}]`).join(", ") || "no filters"} ·{" "}
                  {Object.entries(f.strategy.exits).map(([k, v]) => `${k} ${Object.entries(v)[0].join(" ")}`).join(", ")}</td>
                <td className="num">{r2(f.design.expectancy_r)} <span className="muted small">{f.design.trades}</span></td>
                <td className="num">{f.design.max_drawdown_r != null ? `${f.design.max_drawdown_r.toFixed(1)}R` : "–"}</td>
                <td className={`num ${(f.test.expectancy_r ?? -1) > 0 ? "good-text" : ""}`}>{r2(f.test.expectancy_r)}{" "}
                  <span className="muted small">{f.test.trades}</span></td>
                <td>{saved[f.name] ? <span className="muted small">{saved[f.name]}</span>
                     : <button className="link small" onClick={() => save(f)}>Save</button>}</td>
              </tr>))}</tbody>
          </table>)}
          <p className="muted small">{res.how}</p>
        </>
      )}
    </div>
  );
}
