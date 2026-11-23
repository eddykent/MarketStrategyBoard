import { useEffect, useRef, useState } from "react";
import { api, type Chart } from "../api";
import { usePlot } from "../chartFigure";
import { useStored } from "../useStored";
import { IndicatorPicker } from "./IndicatorPicker";

const DEFAULT_INDICATORS = ["EMA(50)", "Bollinger(20,2).upper", "Bollinger(20,2).lower", "RSI(14)",
                            "DoubleExtreme(5,0.5,1.5).top"];

interface Props {
  pairs: string[];
  timeframes: string[];
  version: string | null;   // changes after every refresh, so the chart reloads with new candles
}

/** A chart for any pair and timeframe, with any indicators from the registry. */
export function PairChart({ pairs, timeframes, version }: Props) {
  const [pair, setPair] = useStored("forexstrategyboard.chart.pair", "EURUSD");
  const [tf, setTf] = useStored("forexstrategyboard.chart.tf", "1h");
  const [indicators, setIndicators] = useStored<string[]>("forexstrategyboard.chart.indicators.v3", DEFAULT_INDICATORS);
  const [chart, setChart] = useState<Chart | null>(null);
  const [error, setError] = useState<string | null>(null);
  const el = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!version) return;
    let alive = true;
    setError(null);
    api.chart(pair, tf, { bars: 300, refs: indicators })
      .then((c) => alive && setChart(c))
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [pair, tf, indicators, version]);

  usePlot(el, chart);

  return (
    <section className="card wide">
      <div className="card-head">
        <h2>Chart</h2>
        <div className="filters">
          <label>
            Pair
            <select value={pair} onChange={(e) => setPair(e.target.value)}>
              {(pairs.length ? pairs : [pair]).map((p) => (
                <option key={p} value={p}>{p.slice(0, 3)}/{p.slice(3)}</option>
              ))}
            </select>
          </label>
          <div className="chart-tfs" role="group" aria-label="Chart timeframe">
            {timeframes.map((t) => (
              <button key={t} className={t === tf ? "active" : undefined} onClick={() => setTf(t)}>{t}</button>
            ))}
          </div>
        </div>
      </div>
      <IndicatorPicker refs={indicators} onChange={setIndicators} defaults={DEFAULT_INDICATORS} />
      <p className="muted small">
        Price-type indicators are drawn over the candles, the rest in their own panels; patterns as shapes (hover one
        for its quality). Triangles: signals from <strong>core</strong>. Drag to pan, scroll to zoom, double-click to
        reset.
      </p>
      {error && <p className="banner" role="alert">{error}</p>}
      {!chart && !error && <p className="muted small">Loading chart…</p>}
      <div ref={el} className="chart" />
    </section>
  );
}
