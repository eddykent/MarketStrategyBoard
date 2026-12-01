// Building and drawing Plotly charts, shared by the signal chart and the pair chart.
import { useEffect, type RefObject } from "react";
import type { Chart, Signal } from "./api";
import { BANDS, TV, drawingOrder, histogramColours, isDots, isHistogram, isTrendLine, lineColour, oscillatorBand,
         parseRef } from "./indicatorStyle";

// Lines drawn over the candles or in panels, in order. Picked to stand apart from the
// blue/red candles in both light and dark mode.
const LINE_COLOURS = ["#f5a623", "#a259ff", "#00b8a9", "#e84393", "#8d98a7", "#7bc043"];

export const CONTEXT_AFTER = 40;   // candles shown after the signal, when they exist
export const TF_MINUTES: Record<string, number> = { "5m": 5, "10m": 10, "15m": 15, "1h": 60, "4h": 240, D: 1440, W: 10080 };

// Panel heights in pixels: the candles, each indicator panel, and each filter row.
// GAP_PX: clear space between panels (Kept #90: they looked bunched together).
const PRICE_PX = 300, PANEL_PX = 120, FILTER_ROW_PX = 20, GAP_PX = 34;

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
  const { candles, panels, series } = chart;
  const filters = chart.filters ?? [];
  const zones = chart.zones ?? [];
  const strip = [...filters.map((f) => ({ ...f, zone: false })), ...zones.map((z) => ({ ...z, zone: true }))];
  const zoneColour = "#00b8a9";
  const x = candles.time;
  const text = css("--text"), muted = css("--muted"), border = css("--border"), surface = css("--surface");
  const sideColour = signal?.side === "SELL" ? css("--sell") : css("--buy");
  const step = chart.step_minutes * 60_000;
  const edge = (i: number, end: boolean) => new Date(Date.parse(x[i]) + (end ? 0.5 : -0.5) * step).toISOString();

  // Stack: candles, indicator panels, then one strip for the filters (if any). Heights in pixels.
  const heights = [...panels.map((p) => (p.id === "price" ? PRICE_PX : PANEL_PX)),
                   ...(strip.length ? [FILTER_ROW_PX * strip.length + 10] : [])];
  const plotPx = heights.reduce((a, b) => a + b, 0) + GAP_PX * (heights.length - 1);
  let top = plotPx;
  const domains = heights.map((h) => {
    const d: [number, number] = [Math.max(0, (top - h) / plotPx), top / plotPx];
    top -= h + GAP_PX;
    return d;
  });
  const axis = (i: number) => (i === 0 ? "y" : `y${i + 1}`);
  const axisKey = (i: number) => (i === 0 ? "yaxis" : `yaxis${i + 1}`);
  const stripIndex = panels.length;   // the strip's axis (filters, then filter regions), when there are any

  const data: object[] = [{
    type: "candlestick", name: chart.pair, x, open: candles.open, high: candles.high, low: candles.low,
    close: candles.close, xaxis: "x", yaxis: "y",
    increasing: { line: { color: css("--bull-line"), width: 1 }, fillcolor: css("--bull-fill") },
    decreasing: { line: { color: css("--bear-line"), width: 1 }, fillcolor: css("--bear-fill") },
    hoverlabel: { namelength: 0 },
  }];

  // Each panel has its own key (Kept #90), so colours start again in every panel.
  const legendOf = (p: number) => (p === 0 ? "legend" : `legend${p + 1}`);
  const usedInPanel = new Map<number, number>();
  // TradingView-style indicators (Kept #201): bars for histograms, dots for PSAR, two-colour Supertrend,
  // shaded bands and the Ichimoku cloud, TradingView's colours; anything else keeps the plain line.
  const closes = candles.close;
  let prevBase: string | null = null;
  drawingOrder(series).forEach((s) => {
    const p = panels.findIndex((q) => q.id === s.panel);
    const pr = parseRef(s.ref);
    const name = pr.name.toUpperCase();
    const faint = s.emphasis === false;
    const common = { name: s.ref, x, xaxis: "x", yaxis: axis(p), legend: legendOf(p), opacity: faint ? 0.5 : 1,
                     hovertemplate: `${s.ref}: %{y:.5~g}<extra></extra>` };
    const own = lineColour(pr);
    let colour = own;
    if (!colour) {
      const n = usedInPanel.get(p) ?? 0;
      usedInPanel.set(p, n + 1);
      colour = LINE_COLOURS[n % LINE_COLOURS.length];
    }
    const width = faint ? 1 : 1.6;
    if (isHistogram(pr)) {
      data.push({ ...common, type: "bar", y: s.values, marker: { color: histogramColours(s.values), line: { width: 0 } },
                  width: step * 0.7 });
    } else if (isDots(pr)) {
      // under the candle (green) in an uptrend, over it (red) in a downtrend
      const col = s.values.map((v, i) => (v === null || closes[i] === null ? "rgba(0,0,0,0)"
        : v < (closes[i] as number) ? TV.green : TV.red));
      data.push({ ...common, type: "scatter", mode: "markers", y: s.values,
                  marker: { size: faint ? 3 : 4, color: col, symbol: "circle" } });
    } else if (isTrendLine(pr)) {
      const up = s.values.map((v, i) => (v !== null && closes[i] !== null && v < (closes[i] as number) ? v : null));
      const down = s.values.map((v, i) => (v !== null && closes[i] !== null && v >= (closes[i] as number) ? v : null));
      data.push({ ...common, type: "scatter", mode: "lines", y: up, line: { color: TV.green, width } });
      data.push({ ...common, type: "scatter", mode: "lines", y: down, line: { color: TV.red, width }, showlegend: false });
    } else {
      // a band's lower line fills up to its upper (drawn just before it); Ichimoku's span B fills to span A
      const fills = BANDS.has(name) && pr.output === "lower";
      data.push({ ...common, type: "scatter", mode: "lines", y: s.values,
                  line: { color: colour, width: own && BANDS.has(name) ? 1 : width },
                  ...(fills && prevBase === pr.base ? { fill: "tonexty", fillcolor: "rgba(41,98,255,0.06)" } : {}) });
      // the Ichimoku cloud: green where span A is above span B, red where it's below, as TradingView colours it.
      // Drawn as hidden pairs of lines filled between them, one pair per colour; where the other colour applies the
      // pair closes to zero height (gaps instead made the fill bridge across the chart).
      if (name === "ICHIMOKU" && pr.output === "span_b") {
        const a = series.find((q) => parseRef(q.ref).base === pr.base && parseRef(q.ref).output === "span_a");
        if (a) {
          for (const [aboveIsA, fillcolor] of [[true, "rgba(67,160,71,0.16)"], [false, "rgba(255,82,82,0.16)"]] as const) {
            const lo: (number | null)[] = [], hi: (number | null)[] = [];
            s.values.forEach((vb, i) => {
              const va = a.values[i];
              if (va === null || vb === null) { lo.push(null); hi.push(null); return; }
              const mine = (va >= vb) === aboveIsA;
              lo.push(mine ? Math.min(va, vb) : vb);
              hi.push(mine ? Math.max(va, vb) : vb);
            });
            const hidden = { x, xaxis: "x", yaxis: axis(p), showlegend: false, hoverinfo: "skip", mode: "lines",
                             type: "scatter", line: { width: 0 }, connectgaps: false };
            data.push({ ...hidden, y: lo });
            data.push({ ...hidden, y: hi, fill: "tonexty", fillcolor });
          }
        }
      }
    }
    prevBase = pr.base;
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
        // a calmer pair chart (Kept #202): its many signals a little smaller; a chosen signal still stands out
        marker: { symbol: side === "BUY" ? "triangle-up" : "triangle-down", size: !signal ? 8 : mine ? 11 : 6,
                  color: mine ? colour : alpha(colour, 0.4), line: { width: mine ? 1 : 0, color: surface } },
        text: m.map((s) => `${s.signal}<br>${s.detail}`), hovertemplate: "%{text}<extra></extra>",
      });
    }
  }

  // Chart patterns, all in one format: a filled shape through the swing points, its necklines or
  // trend lines dashed, the target dotted, and a label at the candle that confirmed it.
  // Buy ideas in blue, sell ideas in red, like the signals.
  const annotations: object[] = [];
  const seenGroup = new Set<string>();
  for (const p of chart.patterns ?? []) {
    const colour = p.side === 1 ? css("--buy") : css("--sell");
    const kind = p.name.includes("divergence") ? "divergences" : "patterns";     // divergences: a line between two swings
    const group = `${p.side === 1 ? "Bullish" : "Bearish"} ${kind}`;
    const metrics = Object.entries(p.metrics ?? {})
      .map(([k, v]) => `${k.replace(/_/g, " ")} ${typeof v === "number" ? +v.toFixed(2) : v}`).join(" · ");
    const hover = `<b>${p.name}</b><br>${metrics}${p.target != null ? `<br>target ${p.target.toPrecision(6)}` : ""}`;
    const pts = p.points;
    data.push({
      type: "scatter", mode: "lines+markers", name: group, legendgroup: group, showlegend: !seenGroup.has(group),
      xaxis: "x", yaxis: "y", x: [...pts.map((q) => q[0]), pts[0][0]], y: [...pts.map((q) => q[1]), pts[0][1]],
      fill: "toself", fillcolor: alpha(colour, 0.13), line: { color: colour, width: 2.5 },
      marker: { size: 7, color: colour, line: { width: 1, color: surface } },
      text: [...pts.map(() => hover), hover], hovertemplate: "%{text}<extra></extra>",
    });
    seenGroup.add(group);
    for (const [[x0, y0], [x1, y1]] of p.lines) {
      data.push({ type: "scatter", mode: "lines", xaxis: "x", yaxis: "y", showlegend: false, legendgroup: group,
                  x: [x0, x1], y: [y0, y1], line: { color: colour, width: 2, dash: "dash" }, hoverinfo: "skip" });
    }
    if (p.target != null) {
      data.push({ type: "scatter", mode: "lines", xaxis: "x", yaxis: "y", showlegend: false, legendgroup: group,
                  x: [p.fired, new Date(Date.parse(p.fired) + 12 * step).toISOString()], y: [p.target, p.target],
                  line: { color: alpha(colour, 0.8), width: 2, dash: "dot" },
                  text: ["target", "target"], hovertemplate: `${p.name}: target %{y:.5~g}<extra></extra>` });
    }
    // The label sits ON the pattern (Kept #202, Edward: "labels ... are far from where the chart pattern is"): centred
    // under a bullish shape's lowest point or over a bearish one's highest, small, no arrow.
    const ys = pts.map((q) => q[1]);
    const times = pts.map((q) => Date.parse(q[0]));
    const mid = new Date((Math.min(...times) + Math.max(...times)) / 2).toISOString();
    annotations.push({ x: mid, y: p.side === 1 ? Math.min(...ys) : Math.max(...ys), xref: "x", yref: "y",
                       text: p.name, showarrow: false, yanchor: p.side === 1 ? "top" : "bottom", yshift: p.side === 1 ? -4 : 4,
                       font: { size: 9, color: colour }, bgcolor: alpha(surface, 0.75), borderpad: 1,
                       hovertext: hover, captureevents: true });
  }

  const shapes: object[] = [];
  if (signal) {
    // The candle this signal fired on.
    const t = Date.parse(signal.time);
    shapes.push({ type: "rect", xref: "x", yref: "paper", y0: 0, y1: 1, layer: "below", line: { width: 0 },
                  x0: new Date(t - step * 0.6).toISOString(), x1: new Date(t + step * 0.6).toISOString(),
                  fillcolor: css("--keyinfo") });
  }
  // News: a marker where Market Mood Board first had each story (copies across sources are one story, and
  // stories on the same candle share one marker),
  // plus a faint vertical line when that candle's news is strong (net effect >= 0.6 either way).
  // Blue = good for the pair, red = bad, grey = neutral; hover lists the headlines.
  const news = chart.news ?? [];
  if (news.length && x.length) {
    const first = Date.parse(x[0]);
    const buckets = new Map<number, typeof news>();
    for (const s of news) {
      const k = first + Math.floor((Date.parse(s.time) - first) / step) * step;
      buckets.set(k, [...(buckets.get(k) ?? []), s]);
    }
    const top = Math.max(...chart.candles.high);
    const hx: string[] = [], hy: number[] = [], ht: string[] = [], hc: string[] = [];
    for (const [k, group] of buckets) {
      const net = group.reduce((a, s) => a + (s.effect ?? 0), 0) / group.length;
      const colour = net > 0.1 ? css("--buy") : net < -0.1 ? css("--sell") : muted;
      const at = new Date(k + step / 2).toISOString();
      if (Math.abs(net) >= 0.6) {       // full-height lines for strong news only; the rest is a marker
        shapes.push({ type: "line", xref: "x", yref: "y domain", x0: at, x1: at, y0: 0, y1: 1, layer: "below",
                      line: { color: alpha(colour, 0.3), width: group.length > 2 ? 2 : 1, dash: "dot" } });
      }
      hx.push(at); hy.push(top); hc.push(colour);
      const lines = group.slice(0, 6).map((s) =>
        `${s.effect === null ? "  ·" : (s.effect > 0 ? "+" : "") + s.effect.toFixed(2)} ${s.currency ?? ""}: ${s.title.slice(0, 90)}` +
        ((s.sources ?? 1) > 1 ? ` (${s.sources} sources)` : "") + (s.backlog ? " (backlog)" : ""));
      if (group.length > 6) lines.push(`…and ${group.length - 6} more`);
      ht.push(`News (${group.length} ${group.length === 1 ? "story" : "stories"}):<br>${lines.join("<br>")}`);
    }
    data.push({ type: "scatter", mode: "markers", name: "News", x: hx, y: hy, xaxis: "x", yaxis: "y",
                marker: { symbol: "triangle-down", size: 8, color: hc }, text: ht,
                hovertemplate: "%{text}<extra></extra>", showlegend: true });
  }
  // Scheduled releases (official calendar): a solid amber line at the release time, labelled at the top.
  // Medium-impact ones are thinner and dashed. Hover the label for the full title.
  for (const e of chart.events ?? []) {
    const high = e.impact === "high";
    shapes.push({ type: "line", xref: "x", yref: "y domain", x0: e.time, x1: e.time, y0: 0, y1: 1, layer: "below",
                  line: { color: alpha(css("--warn-fg") || "#c98a00", high ? 0.7 : 0.2), width: high ? 1.5 : 1,
                          dash: high ? "solid" : "dash" } });
    if (high) {
      annotations.push({ x: e.time, y: 1, xref: "x", yref: "y domain", yanchor: "bottom", showarrow: false,
                         text: e.currency, font: { size: 9, color: css("--warn-fg") || "#c98a00" },
                         hovertext: `${e.title}${e.time_known ? "" : " (time not fixed)"}`, captureevents: true });
    }
  }
  panels.forEach((p, i) => {
    for (const level of p.levels) {
      shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, yref: axis(i), y0: level, y1: level,
                    line: { color: muted, width: 1, dash: "dot" } });
    }
    // the oscillator's usual zone shaded, as TradingView does (RSI 30-70, Stochastic 20-80, CCI +-100...)
    const first = series.find((s) => s.panel === p.id);
    const band = p.id !== "price" && first ? oscillatorBand(parseRef(first.ref).name) : null;
    if (band) {
      shapes.push({ type: "rect", xref: "paper", x0: 0, x1: 1, yref: axis(i), y0: band[0], y1: band[1], layer: "below",
                    line: { width: 0 }, fillcolor: alpha(TV.purple, 0.08) });
      for (const y of band) {
        shapes.push({ type: "line", xref: "paper", x0: 0, x1: 1, yref: axis(i), y0: y, y1: y, layer: "below",
                      line: { color: alpha(muted, 0.6), width: 1, dash: "dash" } });
      }
    }
  });

  // Behind the candles: where EVERY filter passed for this side (side colour), and where every
  // filter region holds (teal).
  for (const [rows, colour] of [[filters, sideColour], [zones, zoneColour]] as const) {
    if (!rows.length) continue;
    const allPass = x.map((_, i) => rows.every((f) => f.passed[i] === true));
    for (const [a, b, ok] of runs(allPass)) {
      if (ok) shapes.push({ type: "rect", layer: "below", line: { width: 0 }, xref: "x", yref: "y domain",
                            x0: edge(a, false), x1: edge(b, true), y0: 0, y1: 1, fillcolor: alpha(colour, 0.09) });
    }
  }
  // The strip: one row per filter / filter region, coloured where it held, grey where it didn't.
  strip.forEach((f, row) => {
    for (const [a, b, ok] of runs(f.passed)) {
      if (ok === null) continue;
      shapes.push({ type: "rect", line: { width: 0 }, xref: "x", yref: axis(stripIndex),
                    x0: edge(a, false), x1: edge(b, true), y0: row - 0.38, y1: row + 0.38,
                    fillcolor: ok ? alpha(f.zone ? zoneColour : sideColour, 0.75) : alpha(muted, 0.25) });
    }
    data.push({
      type: "scatter", mode: "markers", x, y: x.map(() => row), xaxis: "x", yaxis: axis(stripIndex),
      marker: { size: 1, opacity: 0 }, showlegend: false,
      text: f.passed.map((p) => `${f.label} [${f.timeframe}]: ${p === null ? "no data" : p ? "holds" : "doesn't hold"}`),
      hovertemplate: "%{text}<extra></extra>",
    });
  });

  const intraday = chart.step_minutes < 1440;
  const layout: Record<string, unknown> = {
    paper_bgcolor: surface, plot_bgcolor: surface, font: { color: text, size: 11 },
    // room above the plot for the high-impact news labels (USD, EUR...), which were clipped (UI review 2026-12-01)
    margin: { l: 8, r: strip.length ? 84 : 64, t: (chart.events ?? []).some((e) => e.impact === "high") ? 22 : 8, b: 32 },
    height: plotPx + 40, annotations,
    showlegend: true,
    hovermode: "x unified", dragmode: "pan", shapes,
    xaxis: { type: "date", anchor: axis(heights.length - 1), rangeslider: { visible: false },
             rangebreaks: gaps(x, chart.step_minutes), gridcolor: border, linecolor: border, tickangle: 0,
             // Labels evenly spaced by candle, not by calendar, so the hidden weekend can't squash two together.
             ...evenTicks(x, intraday),
             showspikes: true, spikemode: "across", spikethickness: 1, spikecolor: muted },
  };
  panels.forEach((p, i) => {
    // The panel's own key, inside its top-left corner (Kept #90), and a frame so panels read as separate charts.
    layout[i === 0 ? "legend" : `legend${i + 1}`] = {
      orientation: "h", x: 0.005, xanchor: "left", y: domains[i][1], yanchor: "top", yref: "paper",
      bgcolor: alpha(surface, 0.8), bordercolor: border, borderwidth: 1, font: { size: 10 },
    };
    shapes.push({ type: "rect", xref: "paper", yref: "paper", x0: 0, x1: 1, y0: domains[i][0], y1: domains[i][1],
                  line: { color: border, width: 1 }, fillcolor: "rgba(0,0,0,0)", layer: "below" });
    layout[axisKey(i)] = {
      domain: domains[i], anchor: "x", side: "right", gridcolor: border, zerolinecolor: border,
      tickformat: p.id === "price" ? ".5~g" : undefined,
      title: p.id === "price" ? undefined : { text: p.id, font: { size: 10, color: muted } },
      ...(p.bounds ? { range: [p.bounds[0] - 5, p.bounds[1] + 5] } : {}),
    };
  });
  if (strip.length) {
    layout[axisKey(stripIndex)] = {
      domain: domains[stripIndex], anchor: "x", side: "right", fixedrange: true, showgrid: false, zeroline: false,
      range: [strip.length - 0.5, -0.5], tickvals: strip.map((_, i) => i),
      ticktext: strip.map((f) => `${f.zone ? "region" : f.label.startsWith("Currency strength") ? "strength" : "filter"} ${f.timeframe}`),
      tickfont: { size: 10, color: muted },
    };
  }
  return { data, layout };
}


export type PriceView = "mid" | "bid" | "ask";

/** The chart with its candles drawn from the bid or ask prices instead of the mid (Kept #203). Indicators, signals
 *  and patterns stay as they are (worked out on the mid). Without bid / ask data the mid is kept. */
export function withPrice(chart: Chart | null, price: PriceView): Chart | null {
  if (!chart || price === "mid") return chart;
  const q = chart.candles[price];
  if (!q) return chart;
  // the legend says which prices these are ("EURUSD · ask"); `pair` is only the candles' name in the figure
  return { ...chart, pair: `${chart.pair} · ${price}`, candles: { ...chart.candles, ...q } };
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
        // no toolbar: on hover it covered the legend (UI review 2026-12-01); drag pans, scroll zooms, double-click resets
        responsive: true, displaylogo: false, scrollZoom: true, displayModeBar: false,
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
