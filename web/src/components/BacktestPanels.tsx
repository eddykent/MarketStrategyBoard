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
  design: { trades: number; expectancy_r: number | null; win_rate: number | null };
  test: { trades: number; expectancy_r: number | null; win_rate: number | null };
  strategy: StrategyFile;
}

/** The strategy finder: searches combinations, ranks on older data, shows newer (unseen) results too. */
export function FinderPanel({ onSaved }: { onSaved: () => void }) {
  const [status, setStatus] = useState<{ state: string; progress: string; error: string | null;
    result: { tried: number; design_test_correlation: number | null; cutoff: string | null; best: Find[]; how: string } | null } | null>(null);
  const [saved, setSaved] = useState<Record<string, string>>({});

  const poll = () => fetch("/api/plugins/backtest/finder/status").then((r) => r.json()).then(setStatus).catch(() => {});
  useEffect(() => { poll(); }, []);
  useEffect(() => {
    if (status?.state !== "running") return;
    const id = setInterval(poll, 2000);
    return () => clearInterval(id);
  }, [status?.state]);

  const start = () => fetch("/api/plugins/backtest/finder/start", { method: "POST", headers: { "Content-Type": "application/json" },
                                                                    body: JSON.stringify({ n: 300 }) })
    .then((r) => r.json()).then(setStatus);

  const save = (f: Find) => api.saveStrategy({ strategy: f.strategy, keep_both: true })
    .then((s) => { setSaved({ ...saved, [f.name]: `saved as "${s.name}" (off)` }); onSaved(); })
    .catch((e: Error) => setSaved({ ...saved, [f.name]: e.message }));

  const res = status?.result;
  return (
    <div className="finder">
      <div className="row-between">
        <h4>Strategy finder <span className="muted small">tries trigger + filter + exit combinations</span></h4>
        <button className="small-btn primary" onClick={start} disabled={status?.state === "running"}>
          {status?.state === "running" ? "Searching…" : res ? "Search again" : "Find strategies"}</button>
      </div>
      {status?.state === "running" && <p className="muted small">Preparing (about a minute the first time): {status.progress}</p>}
      {status?.error && <p className="banner small">{status.error}</p>}
      {res && (
        <>
          <p className="small">Tried {res.tried} combinations. Ranked on history before{" "}
            {res.cutoff ? new Date(res.cutoff).toLocaleDateString() : "–"} (<strong>design</strong>); <strong>test</strong> is
            after it, unseen while choosing. Design/test correlation: <strong>{res.design_test_correlation ?? "–"}</strong>.</p>
          <table className="track-record">
            <thead><tr><th>Name</th><th>Trigger · filters · exits</th><th className="num">Design</th><th className="num">Test (unseen)</th><th /></tr></thead>
            <tbody>{res.best.map((f) => (
              <tr key={f.name}>
                <th scope="row">{f.name}</th>
                <td className="small">{f.trigger} · {f.strategy.filters.map((x) => `${x.when} [${x.timeframe}]`).join(", ") || "no filters"} ·{" "}
                  {Object.entries(f.strategy.exits).map(([k, v]) => `${k} ${Object.entries(v)[0].join(" ")}`).join(", ")}</td>
                <td className="num">{r2(f.design.expectancy_r)} <span className="muted small">{f.design.trades}</span></td>
                <td className={`num ${(f.test.expectancy_r ?? -1) > 0 ? "good-text" : ""}`}>{r2(f.test.expectancy_r)}{" "}
                  <span className="muted small">{f.test.trades}</span></td>
                <td>{saved[f.name] ? <span className="muted small">{saved[f.name]}</span>
                     : <button className="link small" onClick={() => save(f)}>Save</button>}</td>
              </tr>))}</tbody>
          </table>
          <p className="muted small">{res.how}</p>
        </>
      )}
    </div>
  );
}
