// How each indicator is drawn, in TradingView's familiar style (Kept #201, Edward 2026-11-25: "the macd histogram
// should be a histogram not a line, and parabolic sar should be stars on top/bottom etc."). Colours are
// TradingView's defaults, so the charts read like the ones traders already know.
//
// A series' ref is "Name(params).output" (or "Name(params)" for single-output indicators); its style comes from
// the name and the output. Anything not listed keeps the plain line in the board's own palette.

export const TV = {
  blue: "#2962FF", orange: "#FF6D00", purple: "#7E57C2", red: "#F23645", darkRed: "#B71C1C", green: "#089981",
  greenSoft: "#43A047", teal: "#26A69A", tealPale: "#B2DFDB", redSoft: "#FF5252", redPale: "#FFCDD2",
  amber: "#FB8C00", sky: "#2196F3",
};

export interface ParsedRef { name: string; base: string; output: string }

/** "Bollinger(20,2).upper" -> name "Bollinger", base "Bollinger(20,2)", output "upper". A shift like [1] is kept
 *  out of the name. */
export function parseRef(ref: string): ParsedRef {
  const clean = ref.replace(/\[\d+\]$/, "");
  const m = clean.match(/^([A-Za-z]\w*)(\([^)]*\))?(?:\.(\w+))?$/);
  if (!m) return { name: clean, base: clean, output: "value" };
  return { name: m[1], base: m[1] + (m[2] ?? ""), output: m[3] ?? "value" };
}

/** A line colour for an indicator output, or null to fall back to the palette. */
const LINE: Record<string, Record<string, string>> = {
  MACD: { line: TV.blue, signal: TV.orange },
  BOLLINGER: { upper: TV.blue, lower: TV.blue, mid: TV.orange },
  KELTNER: { upper: TV.blue, lower: TV.blue, mid: TV.blue },
  DONCHIAN: { upper: TV.blue, lower: TV.blue, mid: TV.orange },
  ICHIMOKU: { conversion: TV.blue, base: TV.darkRed, span_a: TV.greenSoft, span_b: TV.redSoft },
  RSI: { value: TV.purple }, MFI: { value: TV.purple }, WILLIAMSR: { value: TV.purple },
  STOCHASTIC: { value: TV.blue }, STOCHRSI: { k: TV.blue, d: TV.orange },
  CCI: { value: TV.blue }, ROC: { value: TV.blue }, CMF: { value: TV.greenSoft },
  ADX: { adx: TV.redSoft, plus_di: TV.blue, minus_di: TV.orange },
  AROON: { up: TV.amber, down: TV.sky },
  ATR: { value: TV.darkRed }, VWAP: { value: TV.blue },
};

export function lineColour(p: ParsedRef): string | null {
  return LINE[p.name.toUpperCase()]?.[p.output] ?? null;
}

/** Band indicators: the lower line is filled up to the upper one (drawn right after it). */
export const BANDS = new Set(["BOLLINGER", "KELTNER", "DONCHIAN"]);
const BAND_ORDER = ["mid", "upper", "lower"];

/** Series in drawing order: each band's mid, then upper, then lower (so the lower can fill to the upper), and
 *  Ichimoku's span B straight after span A (the cloud between them). Other series keep their order. */
export function drawingOrder<T extends { ref: string }>(series: T[]): T[] {
  const rank = (s: T) => {
    const p = parseRef(s.ref), n = p.name.toUpperCase();
    if (BANDS.has(n)) return BAND_ORDER.indexOf(p.output);
    if (n === "ICHIMOKU") return ["conversion", "base", "span_a", "span_b"].indexOf(p.output);
    return 0;
  };
  const groups = new Map<string, T[]>();
  for (const s of series) {
    const base = parseRef(s.ref).base;
    groups.set(base, [...(groups.get(base) ?? []), s]);
  }
  return [...groups.values()].flatMap((g) => [...g].sort((a, b) => rank(a) - rank(b)));
}

/** The shaded zone an oscillator's panel gets, as TradingView draws it: [low, high], or null. */
export function oscillatorBand(name: string): [number, number] | null {
  switch (name.toUpperCase()) {
    case "RSI": return [30, 70];
    case "MFI": case "STOCHASTIC": case "STOCHRSI": return [20, 80];
    case "WILLIAMSR": return [-80, -20];
    case "CCI": return [-100, 100];
    default: return null;
  }
}

/** MACD histogram colours as TradingView: growing above zero dark teal, shrinking above zero pale teal; falling
 *  below zero red, recovering below zero pale red. */
export function histogramColours(values: (number | null)[]): string[] {
  return values.map((v, i) => {
    if (v === null) return "rgba(0,0,0,0)";
    const prev = i > 0 ? values[i - 1] : null;
    const growing = prev === null || Math.abs(v) >= Math.abs(prev);
    return v >= 0 ? (growing ? TV.teal : TV.tealPale) : (growing ? TV.redSoft : TV.redPale);
  });
}

/** Is this output drawn as bars? Every histogram output ("hist"), wherever it comes from. */
export const isHistogram = (p: ParsedRef) => p.output === "hist";

/** Parabolic SAR and similar: dots, not a line. */
export const isDots = (p: ParsedRef) => p.name.toUpperCase() === "PSAR";

/** Supertrend: green while under the price (an uptrend), red while over it. */
export const isTrendLine = (p: ParsedRef) => p.name.toUpperCase() === "SUPERTREND";
