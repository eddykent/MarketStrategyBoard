import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type Method, type Signal, type Signals, type Status, type Strength } from "./api";
import { DEFAULT_SORT, type Forming, SignalList, type Sort } from "./components/SignalList";
import { SignalHistory } from "./components/SignalHistory";
import { StatusBar } from "./components/StatusBar";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { PairChart } from "./components/PairChart";
import { CorrelationsCard } from "./components/CorrelationsCard";
import { SignalDetail } from "./components/SignalDetail";
import { SignalModal } from "./components/SignalModal";
import { StrengthHeatmap } from "./components/StrengthHeatmap";
import { signalKey } from "./signalInfo";
import { useStored } from "./useStored";

const POLL_MS = 10_000;
const GOOD = new Set(["filters agree"]);

export default function App() {
  const [method, setMethod] = useStored<Method>("marketstrategyboard.method", "rsi");
  const [bars, setBars] = useStored<number>("marketstrategyboard.bars", 1);
  const [agreeOnly, setAgreeOnly] = useStored<boolean>("marketstrategyboard.agreeOnly", false);
  const [sort, setSort] = useStored<Sort>("marketstrategyboard.sort.v2", DEFAULT_SORT);
  const [focus, setFocus] = useState<string | null>(null);
  const [selected, setSelected] = useState<Signal | null>(null);
  const [strategiesVersion, setStrategiesVersion] = useState(0);   // bumps when a strategy is saved
  const closeSignal = useCallback(() => setSelected(null), []);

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
        .catch(() => alive && setError("Can't reach the MarketStrategyBoard server. Is `python -m marketstrategyboard serve` running?"));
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
  }, [version, method, bars, strategiesVersion]);

  const [forming, setForming] = useState<Forming[]>([]);
  const [showForming, setShowForming] = useStored("showForming", true);
  useEffect(() => {
    if (!version) return;
    fetch("/api/forming/now").then((r) => r.json()).then((d) => setForming(d.forming ?? [])).catch(() => setForming([]));
  }, [version]);
  const formingShown = useMemo(() => forming.filter((f) => !focus || f.pair.includes(focus))
    .sort((a, b) => a.distance_atr - b.distance_atr), [forming, focus]);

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
      <StatusBar status={status} now={now} onRefresh={refresh} version={version}
                 onStrategiesChanged={() => setStrategiesVersion((v) => v + 1)} />
      {error && <p className="banner" role="alert">{error}</p>}
      {!version && !error && <p className="empty">Loading the latest data…</p>}
      <main className="grid">
        <StrengthHeatmap strength={strength} focus={focus} onFocus={setFocus} method={method} onMethod={setMethod} />
        <SignalList
          forming={formingShown}
          showForming={showForming}
          onShowForming={setShowForming}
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
          selected={selected ? signalKey(selected) : null}
          signalIO={(status?.plugins ?? []).some((p) => p.features.includes("signal_io"))}
          onSelect={setSelected}
          history={<ErrorBoundary label="the signal history">
            <SignalHistory version={version} embedded
                           withResults={(status?.plugins ?? []).some((p) => p.features.includes("track_record"))} />
          </ErrorBoundary>}
        />
        <SignalModal open={selected !== null} onClose={closeSignal}>
          {selected && (
            <ErrorBoundary label="the signal details">
              <SignalDetail signal={selected} timeframes={status?.timeframes ?? []} method={method}
                            onClose={closeSignal} />
            </ErrorBoundary>
          )}
        </SignalModal>
        <ErrorBoundary label="the chart">
          <PairChart pairs={status?.pairs ?? []} timeframes={status?.timeframes ?? []} version={version}
                     instruments={status?.instruments} />
        </ErrorBoundary>
        {/* Spreads by hour dropped (Edward, 2026-11-25): not needed on the dashboard; the data stays for filters and
            stop modes. Data feeds moved into a pop-up from the top bar. */}
        <ErrorBoundary label="the correlations">
          <CorrelationsCard version={version} />
        </ErrorBoundary>
      </main>
      <footer className="muted small">
        MarketStrategyBoard is an analysis tool, not financial advice. Trading foreign exchange carries a high risk of losing
        money.
      </footer>
    </div>
  );
}
