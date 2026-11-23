import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Chart, type Signal } from "../api";
import { when } from "../format";

// Lines drawn over the candles or in panels, in order. Picked to stand apart from the
// blue/red candles in both light and dark mode.
const LINE_COLOURS = ["#f5a623", "#a259ff", "#00b8a9", "#e84393", "#8d98a7", "#7bc043"];

const CONTEXT_AFTER = 40;   // candles shown after the signal, when they exist
const TF_MINUTES: Record<string, number> = { "5m": 5, "10m": 10, "15m": 15, "1h": 60, "4h": 240, D: 1440, W: 10080 };

function css(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Hide weekends and other gaps so candles sit side by side (Plotly "rangebreaks"). */
function gaps(times: string[], stepMinutes: number): object[] {
  const step = stepMinutes * 60_000;
  const out: object[] = [];
  for (let i = 1; i < times.length; i++) {
    const prev = Date.parse(times[i - 1]), next = Date.parse(times[i]);
    if (next - prev > step * 1.5) {
      out.push({ values: [new Date(prev + step).toISOString()], dvalue: next - prev - step });
    }
  }
  return out;
}

function buildFigure(chart: Chart, signal: Signal) {
  const { candles, panels, series } = chart;
  const x = candles.time;
  const text = css("--text"), muted = css("--muted"), border = css("--border"), surface = css("--surface");

  // Panels stacked top to bottom: the price chart gets 3 shares of the height, each indicator 1.
  const weights = panels.map((p) => (p.id === "price" ? 3 : 1));
  const total = weights.reduce((a, b) => a + b, 0);
  const gap = 0.03;
  const usable = 1 - gap * (panels.length - 1);
  let top = 1;
  const domains = weights.map((w) => {
    const h = (usable * w) / total;
    const d: [number, number] = [Math.max(0, top - h), top];
    top -= h + gap;
    return d;
  });
  const axis = (i: number) => (i === 0 ? "y" : `y${i + 1}`);
  const axisKey = (i: number) => (i === 0 ? "yaxis" : `yaxis${i + 1}`);

  const data: object[] = [{
    type: "candlestick", name: chart.pair, x, open: candles.open, high: candles.high, low: candles.low,
    close: candles.close, xaxis: "x", yaxis: "y",
    increasing: { line: { color: css("--bull-line"), width: 1 }, fillcolor: css("--bull-fill") },
    decreasing: { line: { color: css("--bear-line"), width: 1 }, fillcolor: css("--bear-fill") },
    hoverlabel: { namelength: 0 },
  }];

  series.forEach((s, i) => {
    const p = panels.findIndex((q) => q.id === s.panel);
    data.push({
      type: "scatter", mode: "lines", name: s.ref, x, y: s.values, xaxis: "x", yaxis: axis(p),
      line: { color: LINE_COLOURS[i % LINE_COLOURS.length], width: 1.5 },
      hovertemplate: `${s.ref}: %{y:.5~g}<extra></extra>`,
    });
  });

  // Every signal on this pair and timeframe: blue triangles under buys, red over sells,
  // nudged just clear of the candle's wick.
  const lows = candles.low.filter((v) => v !== null), highs = candles.high.filter((v) => v !== null);
  const nudge = (Math.max(...highs) - Math.min(...lows)) * 0.02;
  for (const side of ["BUY", "SELL"] as const) {
    const m = chart.signals.filter((s) => s.side === side);
    if (!m.length) continue;
    data.push({
      type: "scatter", mode: "markers", name: side === "BUY" ? "Buy signals" : "Sell signals",
      x: m.map((s) => s.time), xaxis: "x", yaxis: "y",
      y: m.map((s) => (s.price === null ? null : s.price + (side === "BUY" ? -nudge : nudge))),
      marker: { symbol: side === "BUY" ? "triangle-up" : "triangle-down", size: 10,
                color: side === "BUY" ? css("--buy") : css("--sell"), line: { width: 1, color: surface } },
      text: m.map((s) => `${s.signal}<br>${s.detail}`), hovertemplate: "%{text}<extra></extra>",
    });
  }

  const step = chart.step_minutes * 60_000;
  const t = Date.parse(signal.time);
  const shapes: object[] = [{
    // The candle this signal fired on.
    type: "rect", xref: "x", yref: "paper", y0: 0, y1: 1, layer: "below", line: { width: 0 },
    x0: new Date(t - step * 0.6).toISOString(), x1: new Date(t + step * 0.6).toISOString(),
    fillcolor: css("--keyinfo"),
  }];
  panels.forEach((p, i) => {
    for (const level of p.levels) {
      shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, yref: axis(i), y0: level, y1: level,
                    line: { color: muted, width: 1, dash: "dot" } });
    }
  });

  const layout: Record<string, unknown> = {
    paper_bgcolor: surface, plot_bgcolor: surface, font: { color: text, size: 11 },
    margin: { l: 8, r: 64, t: 8, b: 28 }, height: 300 + 110 * (panels.length - 1),
    showlegend: true, legend: { orientation: "h", x: 0, y: 1.0, yanchor: "bottom", font: { size: 11 } },
    hovermode: "x unified", dragmode: "pan", shapes,
    xaxis: { type: "date", anchor: axis(panels.length - 1), rangeslider: { visible: false },
             rangebreaks: gaps(x, chart.step_minutes), gridcolor: border, linecolor: border,
             showspikes: true, spikemode: "across", spikethickness: 1, spikecolor: muted },
  };
  panels.forEach((p, i) => {
    layout[axisKey(i)] = {
      domain: domains[i], anchor: "x", side: "right", gridcolor: border, zerolinecolor: border,
      tickformat: p.id === "price" ? ".5~g" : undefined, fixedrange: false,
      title: p.id === "price" ? undefined : { text: p.id, font: { size: 10, color: muted } },
      ...(p.bounds ? { range: [p.bounds[0] - 5, p.bounds[1] + 5] } : {}),
    };
  });
  return { data, layout };
}

interface Props {
  signal: Signal;
  timeframes: string[];
}

export function SignalChart({ signal, timeframes }: Props) {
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
    api.chart(signal.pair, tf, { bars: 240, end, conditions: ownTf ? conditions : [] })
      .then((c) => alive && setChart(c))
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [signal, tf, conditions]);

  useEffect(() => {
    const node = el.current;
    if (!chart || !node) return;
    let cancelled = false;
    import("plotly.js-finance-dist-min").then(({ default: Plotly }) => {
      if (cancelled) return;
      const { data, layout } = buildFigure(chart, signal);
      Plotly.react(node, data, layout, {
        responsive: true, displaylogo: false, scrollZoom: true,
        modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d", "toImage"],
      });
    });
    return () => { cancelled = true; };
  }, [chart, signal]);

  useEffect(() => {
    const node = el.current;
    return () => {
      if (node) import("plotly.js-finance-dist-min").then(({ default: Plotly }) => Plotly.purge(node));
    };
  }, []);

  return (
    <div className="chart-box" onClick={(e) => e.stopPropagation()}>
      <div className="chart-head">
        <h3>{signal.pair.slice(0, 3)}/{signal.pair.slice(3)} · {tf}</h3>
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
        Highlighted: the candle this signal fired on ({when(signal.time)}).
        Triangles: every signal from <strong>{signal.strategy}</strong> on this chart. Drag to pan, scroll to zoom,
        double-click to reset.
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
