import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Method, type Signals, type Status, type Strength } from "./api";
import { DEFAULT_SORT, SignalList, type Sort } from "./components/SignalList";
import { StatusBar } from "./components/StatusBar";
import { StrengthHeatmap } from "./components/StrengthHeatmap";

const POLL_MS = 10_000;
const GOOD = new Set(["trend agrees", "pullback in trend"]);

function useStored<T>(key: string, initial: T): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(key);
      return raw === null ? initial : (JSON.parse(raw) as T);
    } catch {
      return initial;
    }
  });
  const set = useCallback((v: T) => {
    setValue(v);
    try {
      localStorage.setItem(key, JSON.stringify(v));
    } catch {
      /* storage unavailable: fine, it just won't be remembered */
    }
  }, [key]);
  return [value, set];
}

export default function App() {
  const [method, setMethod] = useStored<Method>("fxboard.method", "rsi");
  const [bars, setBars] = useStored<number>("fxboard.bars", 1);
  const [agreeOnly, setAgreeOnly] = useStored<boolean>("fxboard.agreeOnly", false);
  const [sort, setSort] = useStored<Sort>("fxboard.sort.v2", DEFAULT_SORT);
  const [focus, setFocus] = useState<string | null>(null);

  const [status, setStatus] = useState<Status | null>(null);
  const [strength, setStrength] = useState<Strength | null>(null);
  const [signals, setSignals] = useState<Signals | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  // Clock for the countdown.
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  // Poll status; it tells us when new results are ready.
  useEffect(() => {
    let alive = true;
    const tick = () =>
      api.status()
        .then((s) => { if (alive) { setStatus(s); setError(null); } })
        .catch(() => alive && setError("Can't reach the FXBoard server. Is `python -m fxboard serve` running?"));
    tick();
    const id = setInterval(tick, POLL_MS);
    return () => { alive = false; clearInterval(id); };
  }, []);

  // Reload results whenever a refresh finishes or the view settings change.
  const version = status?.last_refresh ?? null;
  useEffect(() => {
    if (!version) return;
    let alive = true;
    Promise.all([api.strength(method), api.signals(method, bars)])
      .then(([st, sg]) => { if (alive) { setStrength(st); setSignals(sg); } })
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [version, method, bars]);

  const shown = useMemo(() => {
    let list = signals?.signals ?? [];
    if (agreeOnly) list = list.filter((s) => GOOD.has(s.verdict));
    if (focus) list = list.filter((s) => s.pair.includes(focus));
    return list;
  }, [signals, agreeOnly, focus]);

  const refresh = () => {
    api.refresh().then(() => api.status().then(setStatus)).catch((e: Error) => setError(e.message));
  };

  return (
    <div className="app">
      <StatusBar status={status} now={now} method={method} onMethod={setMethod} onRefresh={refresh} />
      {error && <p className="banner" role="alert">{error}</p>}
      {!version && !error && <p className="empty">Loading the latest data…</p>}
      <main className="grid">
        <StrengthHeatmap strength={strength} focus={focus} onFocus={setFocus} />
        <SignalList
          sort={sort}
          onSort={setSort}
          signals={shown}
          total={signals?.count ?? 0}
          bars={bars}
          onBars={setBars}
          agreeOnly={agreeOnly}
          onAgreeOnly={setAgreeOnly}
          focus={focus}
          onClearFocus={() => setFocus(null)}
          timeframes={status?.timeframes ?? []}
          method={method}
        />
      </main>
      <footer className="muted small">
        FXBoard is an analysis tool, not financial advice. Trading foreign exchange carries a high risk of losing
        money.
      </footer>
    </div>
  );
}
