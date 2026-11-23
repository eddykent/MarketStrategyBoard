import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Chart, type Signal } from "../api";
import { when } from "../format";

// Lines drawn over the candles or in panels, in order. Picked to stand apart from the
// blue/red candles in both light and dark mode.
const LINE_COLOURS = ["#f5a623", "#a259ff", "#00b8a9", "#e84393", "#8d98a7", "#7bc043"];

const CONTEXT_AFTER = 40;   // candles shown after the signal, when they exist
const TF_MINUTES: Record<string, number> = { "5m": 5, "10m": 10, "15m": 15, "1h": 60, "4h": 240, D: 1440, W: 10080 };

// Panel heights in pixels: the candles, each indicator panel, and each filter row.
const PRICE_PX = 300, PANEL_PX = 120, FILTER_ROW_PX = 20, GAP_PX = 14;

function css(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Same colour, see-through: works for #rrggbb and rgb()/rgba() values from the CSS. */
function alpha(colour: string, a: number): string {
  if (colour.startsWith("#") && colour.length === 7) {
    const n = parseInt(colour.slice(1), 16);
    return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
  }
  const m = colour.match(/rgba?\(([^,]+),([^,]+),([^,)]+)/);
  return m ? `rgba(${m[1]},${m[2]},${m[3]}, ${a})` : colour;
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

const TICK_INTRADAY = new Intl.DateTimeFormat(undefined, {
  weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
const TICK_DAILY = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** About six time labels, spread evenly over the candles on screen (times in UTC, like the chart). */
function evenTicks(x: string[], intraday: boolean, count = 6) {
  const fmt = intraday ? TICK_INTRADAY : TICK_DAILY;
  const idx = [...new Set(Array.from({ length: count }, (_, i) => Math.round((i * (x.length - 1)) / (count - 1))))];
  return { tickvals: idx.map((i) => x[i]), ticktext: idx.map((i) => fmt.format(new Date(x[i]))) };
}

/** Runs of consecutive candles with the same value, as [first, last, value]. */
function runs<T>(values: T[]): [number, number, T][] {
  const out: [number, number, T][] = [];
  values.forEach((v, i) => {
    const last = out[out.length - 1];
    if (last && last[2] === v && last[1] === i - 1) last[1] = i;
    else out.push([i, i, v]);
  });
  return out;
}

function buildFigure(chart: Chart, signal: Signal) {
  const { candles, panels, series, filters } = chart;
  const x = candles.time;
  const text = css("--text"), muted = css("--muted"), border = css("--border"), surface = css("--surface");
  const sideColour = signal.side === "BUY" ? css("--buy") : css("--sell");
  const step = chart.step_minutes * 60_000;
  const edge = (i: number, end: boolean) => new Date(Date.parse(x[i]) + (end ? 0.5 : -0.5) * step).toISOString();

  // Stack: candles, indicator panels, then one strip for the filters (if any). Heights in pixels.
  const heights = [...panels.map((p) => (p.id === "price" ? PRICE_PX : PANEL_PX)),
                   ...(filters.length ? [FILTER_ROW_PX * filters.length + 10] : [])];
  const plotPx = heights.reduce((a, b) => a + b, 0) + GAP_PX * (heights.length - 1);
  let top = plotPx;
  const domains = heights.map((h) => {
    const d: [number, number] = [Math.max(0, (top - h) / plotPx), top / plotPx];
    top -= h + GAP_PX;
    return d;
  });
  const axis = (i: number) => (i === 0 ? "y" : `y${i + 1}`);
  const axisKey = (i: number) => (i === 0 ? "yaxis" : `yaxis${i + 1}`);
  const stripIndex = panels.length;   // the filter strip's axis, when there are filters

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

  // Signals: this signal's own trigger stands out; the strategy's other signals are small and faint.
  // Blue triangles under buys, red over sells, nudged just clear of the wick.
  const lows = candles.low.filter((v) => v !== null), highs = candles.high.filter((v) => v !== null);
  const nudge = (Math.max(...highs) - Math.min(...lows)) * 0.02;
  for (const mine of [true, false]) {
    for (const side of ["BUY", "SELL"] as const) {
      const m = chart.signals.filter((s) => s.side === side && (s.signal === signal.signal) === mine);
      if (!m.length) continue;
      const colour = side === "BUY" ? css("--buy") : css("--sell");
      data.push({
        type: "scatter", mode: "markers", xaxis: "x", yaxis: "y",
        name: mine ? `${signal.signal} (${side.toLowerCase()})` : `Other ${signal.strategy} ${side.toLowerCase()}s`,
        x: m.map((s) => s.time),
        y: m.map((s) => (s.price === null ? null : s.price + (side === "BUY" ? -nudge : nudge))),
        marker: { symbol: side === "BUY" ? "triangle-up" : "triangle-down", size: mine ? 11 : 6,
                  color: mine ? colour : alpha(colour, 0.4), line: { width: mine ? 1 : 0, color: surface } },
        text: m.map((s) => `${s.signal}<br>${s.detail}`), hovertemplate: "%{text}<extra></extra>",
      });
    }
  }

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

  if (filters.length) {
    // Behind the candles: where EVERY filter passed for this side.
    const allPass = x.map((_, i) => filters.every((f) => f.passed[i] === true));
    for (const [a, b, ok] of runs(allPass)) {
      if (ok) shapes.push({ type: "rect", layer: "below", line: { width: 0 }, xref: "x", yref: "y domain",
                            x0: edge(a, false), x1: edge(b, true), y0: 0, y1: 1, fillcolor: alpha(sideColour, 0.09) });
    }
    // The strip: one row per filter, coloured where it passed, grey where it would have blocked.
    filters.forEach((f, row) => {
      for (const [a, b, ok] of runs(f.passed)) {
        if (ok === null) continue;
        shapes.push({ type: "rect", line: { width: 0 }, xref: "x", yref: axis(stripIndex),
                      x0: edge(a, false), x1: edge(b, true), y0: row - 0.38, y1: row + 0.38,
                      fillcolor: ok ? alpha(sideColour, 0.75) : alpha(muted, 0.25) });
      }
    });
    // Invisible points so hovering a row says what it is.
    filters.forEach((f, row) => data.push({
      type: "scatter", mode: "markers", x, y: x.map(() => row), xaxis: "x", yaxis: axis(stripIndex),
      marker: { size: 1, opacity: 0 }, showlegend: false,
      text: f.passed.map((p) => `${f.label} [${f.timeframe}]: ${p === null ? "no data" : p ? "passed" : "blocked"}`),
      hovertemplate: "%{text}<extra></extra>",
    }));
  }

  const intraday = chart.step_minutes < 1440;
  const layout: Record<string, unknown> = {
    paper_bgcolor: surface, plot_bgcolor: surface, font: { color: text, size: 11 },
    margin: { l: 8, r: filters.length ? 84 : 64, t: 8, b: 32 }, height: plotPx + 40,
    showlegend: true, legend: { orientation: "h", x: 0, y: 1.0, yanchor: "bottom", font: { size: 11 } },
    hovermode: "x unified", dragmode: "pan", shapes,
    xaxis: { type: "date", anchor: axis(heights.length - 1), rangeslider: { visible: false },
             rangebreaks: gaps(x, chart.step_minutes), gridcolor: border, linecolor: border, tickangle: 0,
             // Labels evenly spaced by candle, not by calendar, so the hidden weekend can't squash two together.
             ...evenTicks(x, intraday),
             showspikes: true, spikemode: "across", spikethickness: 1, spikecolor: muted },
  };
  panels.forEach((p, i) => {
    layout[axisKey(i)] = {
      domain: domains[i], anchor: "x", side: "right", gridcolor: border, zerolinecolor: border,
      tickformat: p.id === "price" ? ".5~g" : undefined,
      title: p.id === "price" ? undefined : { text: p.id, font: { size: 10, color: muted } },
      ...(p.bounds ? { range: [p.bounds[0] - 5, p.bounds[1] + 5] } : {}),
    };
  });
  if (filters.length) {
    layout[axisKey(stripIndex)] = {
      domain: domains[stripIndex], anchor: "x", side: "right", fixedrange: true, showgrid: false, zeroline: false,
      range: [filters.length - 0.5, -0.5], tickvals: filters.map((_, i) => i),
      ticktext: filters.map((f) => `${f.label.startsWith("Currency strength") ? "strength" : "filter"} ${f.timeframe}`),
      tickfont: { size: 10, color: muted },
    };
  }
  return { data, layout };
}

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
                                 strategy: signal.strategy, method })
      .then((c) => alive && setChart(c))
      .catch((e: Error) => alive && setError(e.message));
    return () => { alive = false; };
  }, [signal, tf, conditions, method]);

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

  const side = signal.side === "BUY" ? "buy" : "sell";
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
