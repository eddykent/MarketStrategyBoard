import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Chart, type Signal } from "../api";
import { CONTEXT_AFTER, TF_MINUTES, type PriceView, usePlot, withPrice } from "../chartFigure";
import { useStored } from "../useStored";
import { PriceSwitch } from "./PriceSwitch";
import { when } from "../format";
import { label } from "../instruments";

interface Props {
  signal: Signal;
  timeframes: string[];
  method: string;
}

export function SignalChart({ signal, timeframes, method }: Props) {
  const [tf, setTf] = useState(signal.timeframe);
  const [chart, setChart] = useState<Chart | null>(null);
  const [error, setError] = useState<string | null>(null);
  const el = useRef<HTMLDivElement>(null);

  // The conditions this signal was made of, on its own timeframe (others are listed below the chart).
  const conditions = useMemo(
    () => signal.components.filter((c) => c.condition && c.timeframe === signal.timeframe).map((c) => c.condition!),
    [signal],
  );
  const elsewhere = signal.components.filter((c) => c.condition && c.timeframe !== signal.timeframe);

  useEffect(() => {
    let alive = true;
    setError(null);
    const ownTf = tf === signal.timeframe;
    // Centre on the signal: show some candles after it too, when they exist.
    const stepMs = (TF_MINUTES[tf] ?? 15) * 60_000;
    const end = ownTf ? new Date(Date.parse(signal.time) + CONTEXT_AFTER * stepMs).toISOString() : undefined;
    api.chart(signal.pair, tf, { bars: 240, end, conditions: ownTf ? conditions : [], side: signal.side,
                                 strategy: signal.strategy, method, focus: ownTf ? signal.time : undefined })
      .then((c) => alive && setChart(c))
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [signal, tf, conditions, method]);

  const [price, setPrice] = useStored<PriceView>("marketstrategyboard.chart.price", "mid");   // Kept #203
  const shown = useMemo(() => withPrice(chart, price), [chart, price]);
  usePlot(el, shown, signal);

  const side = signal.side === "BUY" ? "buy" : "sell";
  return (
    <div className="chart-box" onClick={(e) => e.stopPropagation()}>
      <div className="chart-head">
        <h3>{label(signal.pair)} · {tf}</h3>
        <PriceSwitch chart={chart} price={price} onPrice={setPrice} />
        <div className="chart-tfs" role="group" aria-label="Chart timeframe">
          {timeframes.map((t) => (
            <button key={t} className={t === tf ? "active" : undefined} onClick={() => setTf(t)}>{t}</button>
          ))}
        </div>
      </div>
      {error && <p className="banner" role="alert">{error}</p>}
      {!chart && !error && <p className="muted small">Loading chart…</p>}
      <div ref={el} className="chart" />
      <p className="muted small chart-note">
        Highlighted: the candle this signal fired on ({when(signal.time)}). Large triangles: other times{" "}
        <strong>{signal.signal}</strong> fired here; small ones: the rest of <strong>{signal.strategy}</strong>.
        {chart && chart.filters.length > 0 && (
          <> Bottom strip, one row per filter: <span className={`side ${side}`}>coloured</span> where it would
          pass for a {side}, grey where it would block ({chart.filters.map((f) => `${f.label} on ${f.timeframe}`)
          .join("; ")}). Shaded background: every filter passed.</>
        )}
        {" "}Drag to pan, scroll to zoom, double-click to reset.
        {tf !== signal.timeframe && " Indicator lines are drawn on the signal's own timeframe only."}
      </p>
      {elsewhere.length > 0 && (
        <p className="muted small">
          Also checked on other timeframes:{" "}
          {elsewhere.map((c, i) => (
            <span key={i}>{i > 0 && "; "}{c.condition} [{c.timeframe}] {c.passed ? "✓" : "✗"}</span>
          ))}
        </p>
      )}
    </div>
  );
}
