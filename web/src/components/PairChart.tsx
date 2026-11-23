import { useEffect, useRef, useState } from "react";
import { api, type Chart } from "../api";
import { usePlot } from "../chartFigure";
import { useStored } from "../useStored";

const DEFAULT_INDICATORS = "EMA(50), Bollinger(20,2).upper, Bollinger(20,2).lower, RSI(14), DoubleExtreme.top";

/** Split "EMA(50), MACD(12,26,9).hist" on the commas between references, not those inside brackets. */
export function splitRefs(text: string): string[] {
  const out: string[] = [];
  let depth = 0, cur = "";
  for (const ch of text) {
    if (ch === "(") depth++;
    if (ch === ")") depth = Math.max(0, depth - 1);
    if (ch === "," && depth === 0) { out.push(cur); cur = ""; } else cur += ch;
  }
  out.push(cur);
  return out.map((r) => r.trim()).filter(Boolean);
}

interface Props {
  pairs: string[];
  timeframes: string[];
  version: string | null;   // changes after every refresh, so the chart reloads with new candles
}

/** A chart for any pair and timeframe, with any indicators from the registry. */
export function PairChart({ pairs, timeframes, version }: Props) {
  const [pair, setPair] = useStored("forexstrategyboard.chart.pair", "EURUSD");
  const [tf, setTf] = useStored("forexstrategyboard.chart.tf", "1h");
  const [indicators, setIndicators] = useStored("forexstrategyboard.chart.indicators.v2", DEFAULT_INDICATORS);
  const [draft, setDraft] = useState(indicators);
  const [chart, setChart] = useState<Chart | null>(null);
  const [error, setError] = useState<string | null>(null);
  const el = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!version) return;
    let alive = true;
    setError(null);
    api.chart(pair, tf, { bars: 300, refs: splitRefs(indicators) })
      .then((c) => alive && setChart(c))
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [pair, tf, indicators, version]);

  usePlot(el, chart);

  const apply = () => setIndicators(draft.trim() || DEFAULT_INDICATORS);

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
      <form className="indicator-form" onSubmit={(e) => { e.preventDefault(); apply(); }}>
        <label htmlFor="chart-indicators">Indicators</label>
        <input id="chart-indicators" value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={apply}
               spellCheck={false} placeholder={DEFAULT_INDICATORS} />
        <button type="submit">Draw</button>
      </form>
      <p className="muted small">
        Any indicator ForexStrategyBoard knows, comma-separated: e.g. <code>EMA(200)</code>, <code>CCI(20)</code>,{" "}
        <code>MACD(12,26,9).hist</code>, <code>Aroon(25).up</code>. <code>DoubleExtreme.top</code> draws double tops
        and bottoms (hover one for its quality). Triangles: signals from <strong>core</strong>.
        Drag to pan, scroll to zoom, double-click to reset.
      </p>
      {error && <p className="banner" role="alert">{error}</p>}
      {!chart && !error && <p className="muted small">Loading chart…</p>}
      <div ref={el} className="chart" />
    </section>
  );
}
