import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { RowsTable, type Column } from "./RowsTable";
import { label } from "../instruments";

// Every signal the board has logged, to browse, sort and search: which strategy made it, and (with the
// Backtest add-on) how it went under that strategy's exits. Folded away by default so the page stays calm.

interface LogRow {
  strategy: string; pair: string; timeframe: string; time: string; signal: string; side: string;
  verdict: string | null; first_seen: string; source: string;
}
interface Result { strategy: string; pair: string; timeframe: string; time: string; signal: string;
  outcome: string; r: number | null; held: number | null }
type Row = Record<string, unknown> & { seen: string; strategy_name: string; pair: string; timeframe: string;
  signal: string; side: string; verdict: string; source: string; outcome: string | null; r: number | null };

const KEY = "fsb.history.open";
const key = (x: { strategy: string; pair: string; timeframe: string; time: string; signal: string }) =>
  `${x.strategy}|${x.pair}|${x.timeframe}|${Date.parse(x.time)}|${x.signal}`;

export function SignalHistory({ version, withResults, embedded = false }: { version: string | null; withResults: boolean;
                                                                            embedded?: boolean }) {
  const [openState, setOpen] = useState(() => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } });
  const open = embedded || openState;          // as a tab in the Signals card (Edward, 2026-11-25) it's always open
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [strategy, setStrategy] = useState("");
  const [result, setResult] = useState("");

  const toggle = () => setOpen((o) => { try { localStorage.setItem(KEY, o ? "0" : "1"); } catch { /* fine */ } return !o; });

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setError(null);
    Promise.all([
      fetch("/api/log?limit=5000").then((r) => r.json()) as Promise<{ rows: LogRow[] }>,
      api.strategies().catch(() => ({ strategies: [] })),
      withResults ? fetch("/api/plugins/backtest/signal-results?limit=5000").then((r) => (r.ok ? r.json() : { results: [] }))
        .catch(() => ({ results: [] })) as Promise<{ results: Result[] }> : Promise.resolve({ results: [] as Result[] }),
    ]).then(([log, st, res]) => {
      if (!alive) return;
      const names = new Map(st.strategies.map((s) => [s.id, s.name]));
      const got = new Map(res.results.map((x) => [key(x), x]));
      setRows(log.rows.map((s) => {
        const g = got.get(key(s));
        return { seen: s.first_seen, strategy_name: names.get(s.strategy) ?? s.strategy, pair: s.pair,
                 timeframe: s.timeframe, signal: s.signal, side: s.side, verdict: s.verdict ?? "", source: s.source,
                 outcome: g?.outcome ?? null, r: g?.r ?? null };
      }));
    }).catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [open, version, withResults]);

  const strategies = useMemo(() => [...new Set((rows ?? []).map((r) => r.strategy_name))].sort(), [rows]);
  const filtered = useMemo(() => (rows ?? []).filter((r) =>
    (!strategy || r.strategy_name === strategy) &&
    (!result || (result === "win" ? (r.r ?? 0) > 0 : result === "loss" ? (r.r ?? 0) < 0 && r.r !== null
      : r.outcome === null || r.outcome === "open"))), [rows, strategy, result]);

  const cols: Column<Row>[] = [
    // dates and names as on the Latest tab ("1 Dec 26, 15:01", "AUD/NZD", "Brent"), not "01/12/2026" and raw codes
    { key: "seen", label: "Seen", render: (r) => new Date(r.seen).toLocaleString("en-GB", {
      day: "numeric", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit" }) },
    { key: "strategy_name", label: "Strategy" },
    { key: "pair", label: "Instrument", render: (r) => label(r.pair) },
    { key: "timeframe", label: "TF" },
    { key: "side", label: "Side", render: (r) => <span className={r.side === "BUY" ? "buy-text" : "sell-text"}>{r.side}</span> },
    { key: "signal", label: "Signal" },
    { key: "verdict", label: "Filters", title: "What the signal's filters said when it was logged" },
    ...(withResults ? [
      { key: "outcome", label: "Result", render: (r: Row) => r.outcome ?? "–" } as Column<Row>,
      { key: "r", label: "R", num: true, title: "Result in multiples of the risk, after spread",
        render: (r: Row) => (r.r == null ? "–" : `${r.r > 0 ? "+" : ""}${r.r.toFixed(2)}`) } as Column<Row>,
    ] : []),
  ];

  const body = open && (error ? <p className="banner small">{error}</p> : !rows ? <p className="empty">Loading…</p> : (
    <RowsTable rows={filtered} columns={cols} placeholder="Search instrument, signal, strategy…"
      rowClass={(r) => (r.r == null ? undefined : r.r > 0 ? "row-win" : r.r < 0 ? "row-loss" : undefined)}
      extra={<>
        <select value={strategy} onChange={(e) => setStrategy(e.target.value)} aria-label="Strategy">
          <option value="">All strategies</option>{strategies.map((s) => <option key={s}>{s}</option>)}</select>
        {withResults && <select value={result} onChange={(e) => setResult(e.target.value)} aria-label="Result">
          <option value="">Any result</option><option value="win">Won</option><option value="loss">Lost</option>
          <option value="open">Still open / unknown</option></select>}
      </>}
      empty="No signals match." />
  ));
  if (embedded) {
    return (
      <div className="history embedded">
        <p className="muted small">Every logged signal{withResults ? ", with how it went under its strategy's exits" : ""}.</p>
        {body}
        {!withResults && <p className="muted small">Results per signal come with the MarketStrategyBoard Backtest add-on.</p>}
      </div>
    );
  }
  return (
    <section className="card history">
      <div className="card-head">
        <h2><button className="link fold" onClick={toggle} aria-expanded={open}>{open ? "▾" : "▸"} Signal history</button></h2>
        <span className="muted small">every logged signal{withResults ? ", with how it went under its strategy's exits" : ""}</span>
      </div>
      {open && (error ? <p className="banner small">{error}</p> : !rows ? <p className="empty">Loading…</p> : (
        <RowsTable rows={filtered} columns={cols} placeholder="Search pair, signal, strategy…"
          rowClass={(r) => (r.r == null ? undefined : r.r > 0 ? "row-win" : r.r < 0 ? "row-loss" : undefined)}
          extra={<>
            <select value={strategy} onChange={(e) => setStrategy(e.target.value)} aria-label="Strategy">
              <option value="">All strategies</option>{strategies.map((s) => <option key={s}>{s}</option>)}</select>
            {withResults && <select value={result} onChange={(e) => setResult(e.target.value)} aria-label="Result">
              <option value="">Any result</option><option value="win">Won</option><option value="loss">Lost</option>
              <option value="open">Still open / unknown</option></select>}
          </>}
          empty="No signals match." />
      ))}
      {open && !withResults && <p className="muted small">Results per signal come with the MarketStrategyBoard Backtest add-on.</p>}
    </section>
  );
}
