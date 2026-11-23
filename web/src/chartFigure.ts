// Building and drawing Plotly charts, shared by the signal chart and the pair chart.
import { useEffect, type RefObject } from "react";
import type { Chart, Signal } from "./api";

// Lines drawn over the candles or in panels, in order. Picked to stand apart from the
// blue/red candles in both light and dark mode.
const LINE_COLOURS = ["#f5a623", "#a259ff", "#00b8a9", "#e84393", "#8d98a7", "#7bc043"];

export const CONTEXT_AFTER = 40;   // candles shown after the signal, when they exist
export const TF_MINUTES: Record<string, number> = { "5m": 5, "10m": 10, "15m": 15, "1h": 60, "4h": 240, D: 1440, W: 10080 };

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

/** The whole Plotly figure for a chart. `signal` (optional) is highlighted and its trigger emphasised. */
export function buildFigure(chart: Chart, signal: Signal | null = null) {
  const { candles, panels, series, filters } = chart;
  const x = candles.time;
  const text = css("--text"), muted = css("--muted"), border = css("--border"), surface = css("--surface");
  const sideColour = signal?.side === "SELL" ? css("--sell") : css("--buy");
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

  // Signals: with a chosen signal, its own trigger stands out and the strategy's other signals are
  // small and faint; without one, all are drawn the same. Blue triangles under buys, red over sells,
  // nudged just clear of the wick.
  const lows = candles.low.filter((v) => v !== null), highs = candles.high.filter((v) => v !== null);
  const nudge = (Math.max(...highs) - Math.min(...lows)) * 0.02;
  for (const mine of signal ? [true, false] : [true]) {
    for (const side of ["BUY", "SELL"] as const) {
      const m = chart.signals.filter((s) => s.side === side && (!signal || (s.signal === signal.signal) === mine));
      if (!m.length) continue;
      const colour = side === "BUY" ? css("--buy") : css("--sell");
      data.push({
        type: "scatter", mode: "markers", xaxis: "x", yaxis: "y",
        name: !signal ? `${side === "BUY" ? "Buy" : "Sell"} signals`
          : mine ? `${signal.signal} (${side.toLowerCase()})` : `Other ${signal.strategy} ${side.toLowerCase()}s`,
        x: m.map((s) => s.time),
        y: m.map((s) => (s.price === null ? null : s.price + (side === "BUY" ? -nudge : nudge))),
        marker: { symbol: side === "BUY" ? "triangle-up" : "triangle-down", size: mine ? 11 : 6,
                  color: mine ? colour : alpha(colour, 0.4), line: { width: mine ? 1 : 0, color: surface } },
        text: m.map((s) => `${s.signal}<br>${s.detail}`), hovertemplate: "%{text}<extra></extra>",
      });
    }
  }

  // Chart patterns: a line through the two peaks/troughs and the swing between them, a dashed
  // neckline up to the candle that confirmed it, and a dotted line at the measured-move target.
  // Bottoms (buy ideas) in blue, tops in red, like the signals.
  for (const side of [1, -1] as const) {
    const ps = (chart.patterns ?? []).filter((p) => p.side === side);
    if (!ps.length) continue;
    const colour = side === 1 ? css("--buy") : css("--sell");
    const label = side === 1 ? "Double bottoms" : "Double tops";
    const hover = (p: (typeof ps)[number]) =>
      `<b>${p.name}</b><br>height ${p.height_atr.toFixed(1)} ATR · peaks ${p.mismatch_atr.toFixed(2)} ATR apart` +
      `<br>${p.width} candles wide · balance ${p.balance.toFixed(2)} · broke by ${p.break_atr.toFixed(2)} ATR` +
      `<br>neckline ${p.neckline.toPrecision(6)} · target ${p.target.toPrecision(6)}`;
    const shape = ps.flatMap((p) => [[p.first, p.first_price], [p.middle, p.neckline], [p.second, p.second_price],
                                     [null, null]]);
    data.push({
      type: "scatter", mode: "lines+markers", name: label, xaxis: "x", yaxis: "y",
      x: shape.map((q) => q[0]), y: shape.map((q) => q[1]), connectgaps: false,
      line: { color: colour, width: 2 }, marker: { size: 5, color: colour },
      fill: "none", text: ps.flatMap((p) => [hover(p), hover(p), hover(p), ""]),
      hovertemplate: "%{text}<extra></extra>",
    });
    const neck = ps.flatMap((p) => [[p.middle, p.neckline], [p.fired, p.neckline], [null, null]]);
    data.push({
      type: "scatter", mode: "lines", name: `${label}: neckline`, xaxis: "x", yaxis: "y", showlegend: false,
      x: neck.map((q) => q[0]), y: neck.map((q) => q[1]), line: { color: colour, width: 1.5, dash: "dash" },
      hoverinfo: "skip",
    });
    const target = ps.flatMap((p) => [[p.fired, p.target],
                                       [new Date(Date.parse(p.fired) + 12 * step).toISOString(), p.target],
                                       [null, null]]);
    data.push({
      type: "scatter", mode: "lines", name: `${label}: target`, xaxis: "x", yaxis: "y", showlegend: false,
      x: target.map((q) => q[0]), y: target.map((q) => q[1]), line: { color: alpha(colour, 0.7), width: 1.5, dash: "dot" },
      text: ps.map(() => "measured-move target").flatMap((t) => [t, t, ""]), hovertemplate: "%{text}<extra></extra>",
    });
  }

  const shapes: object[] = [];
  if (signal) {
    // The candle this signal fired on.
    const t = Date.parse(signal.time);
    shapes.push({ type: "rect", xref: "x", yref: "paper", y0: 0, y1: 1, layer: "below", line: { width: 0 },
                  x0: new Date(t - step * 0.6).toISOString(), x1: new Date(t + step * 0.6).toISOString(),
                  fillcolor: css("--keyinfo") });
  }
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


/** Draw (or redraw) `chart` into the element. Plotly is loaded the first time a chart is drawn. */
export function usePlot(el: RefObject<HTMLDivElement>, chart: Chart | null, signal: Signal | null = null) {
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
  }, [el, chart, signal]);

  useEffect(() => {
    const node = el.current;
    return () => {
      if (node) import("plotly.js-finance-dist-min").then(({ default: Plotly }) => Plotly.purge(node));
    };
  }, [el]);
}
