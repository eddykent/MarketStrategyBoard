import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Chart } from "../api";
import { type PriceView, usePlot, withPrice } from "../chartFigure";
import { PriceSwitch } from "./PriceSwitch";
import { useStored } from "../useStored";
import { IndicatorPicker } from "./IndicatorPicker";
import { ZonePicker } from "./ZonePicker";
import { label } from "../instruments";

// a calmer default chart (Kept #202, Edward: "the default chart is very busy"): one trend line and RSI; add more
// with "+ Add indicator"
const DEFAULT_INDICATORS = ["EMA(50)", "RSI(14)"];
const DEFAULT_PATTERNS = ["DoubleExtreme(5,0.5,1.5).top", "HeadShoulders(5,0.5,1.5).bull"];
// Pattern size (Kept #90): candles each side a swing needs. Bigger = patterns spanning more candles.
const PATTERN_SIZES: [number, string][] = [[0, "as set"], [5, "small (5)"], [10, "medium (10)"], [15, "large (15)"],
                                          [25, "very large (25)"]];

interface Props {
  pairs: string[];
  timeframes: string[];
  instruments?: Record<string, { name: string; kind: string; timeframes: string[] }>;   // shares: D and W only
  version: string | null;   // changes after every refresh, so the chart reloads with new candles
}

/** A chart for any pair and timeframe, with any indicators from the registry. */
export function PairChart({ pairs, timeframes, version, instruments }: Props) {
  const [pair, setPair] = useStored("marketstrategyboard.chart.pair", "EURUSD");
  const [tf, setTf] = useStored("marketstrategyboard.chart.tf", "1h");
  const [indicators, setIndicators] = useStored<string[]>("marketstrategyboard.chart.indicators.v4", DEFAULT_INDICATORS);
  const [patterns, setPatterns] = useStored<string[]>("marketstrategyboard.chart.patterns", DEFAULT_PATTERNS);
  const [zones, setZones] = useStored<string[]>("marketstrategyboard.chart.zones", []);
  const [patternOrder, setPatternOrder] = useStored<number>("marketstrategyboard.chart.patternOrder", 10);
  const [chart, setChart] = useState<Chart | null>(null);
  const [error, setError] = useState<string | null>(null);
  const el = useRef<HTMLDivElement>(null);
  const tfs = instruments?.[pair]?.timeframes ?? timeframes;
  useEffect(() => { if (tfs.length && !tfs.includes(tf)) setTf(tfs[0]); }, [pair, tfs.join(",")]);   // eslint-disable-line react-hooks/exhaustive-deps
  const name = (p: string) => (instruments?.[p]?.kind === "stock" ? instruments[p].name : label(p));

  useEffect(() => {
    if (!version) return;
    let alive = true;
    setError(null);
    api.chart(pair, tf, { bars: 300, refs: [...indicators, ...patterns], zones, patternOrder: patternOrder || undefined })
      .then((c) => alive && setChart(c))
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [pair, tf, indicators, patterns, zones, version, patternOrder]);

  const [price, setPrice] = useStored<PriceView>("marketstrategyboard.chart.price", "mid");   // Kept #203
  const shown = useMemo(() => withPrice(chart, price), [chart, price]);
  usePlot(el, shown);

  return (
    <section className="card wide">
      <div className="card-head">
        <h2>Chart</h2>
        <div className="filters">
          <label title="Currency pairs, indices, metals, oil and shares">
            Instrument
            <select value={pair} onChange={(e) => setPair(e.target.value)}>
              {(pairs.length ? pairs : [pair]).map((p) => (
                <option key={p} value={p}>{name(p)}</option>
              ))}
            </select>
          </label>
          <label title="How many candles each side a swing needs before a pattern can use it. Bigger: patterns that span more candles (and fewer of them).">
            Pattern size
            <select value={patternOrder} onChange={(e) => setPatternOrder(Number(e.target.value))}>
              {PATTERN_SIZES.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
            </select>
          </label>
          <PriceSwitch chart={chart} price={price} onPrice={setPrice} />
          <div className="chart-tfs" role="group" aria-label="Chart timeframe">
            {tfs.map((t) => (
              <button key={t} className={t === tf ? "active" : undefined} onClick={() => setTf(t)}>{t}</button>
            ))}
          </div>
        </div>
      </div>
      <IndicatorPicker only="indicators" refs={indicators} onChange={setIndicators} defaults={DEFAULT_INDICATORS} />
      <IndicatorPicker only="patterns" refs={patterns} onChange={setPatterns} defaults={DEFAULT_PATTERNS} />
      <ZonePicker zones={zones} onChange={setZones} timeframes={timeframes} />
      <p className="muted small">
        Price-type indicators are drawn over the candles, the rest in their own panels; patterns as labelled shapes
        (hover one for its quality); filter regions shaded teal where they hold. Triangles: signals from <strong>core</strong>. Drag to pan, scroll to zoom, double-click to
        reset.
      </p>
      {error && <p className="banner" role="alert">{error}</p>}
      {!chart && !error && <p className="muted small">Loading chart…</p>}
      <div ref={el} className="chart" />
    </section>
  );
}
