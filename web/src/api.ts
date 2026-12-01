// Types and fetch helpers for the MarketStrategyBoard API (see marketstrategyboard/api/app.py).

export type Method = "rsi" | "stoch";

export interface Status {
  version: string;
  provider: string;
  base_timeframe: string;
  timeframes: string[];
  pairs_loaded: number;
  pairs_total: number;
  pairs: string[];
  instruments?: Record<string, { name: string; kind: string; unit: string; timeframes: string[] }>;
  data_until: string | null;
  last_refresh: string | null;
  next_refresh: string | null;
  refreshing: boolean;
  last_error: string | null;
  failed_pairs: string[];
  plugins: { name: string; version: string; features: string[] }[];
  news: { url: string; error: string | null; lag_minutes: number } | null;   // Market Mood Board link
}

/** The free teaser: how many live signals a strategy has logged, and whether the add-on is installed. */
export interface StrategyStats {
  strategy: string;
  logged: number;
  track_record: "locked" | "available";
}

/** One line of a track record, as the add-on reports it. The free app only displays these. */
export interface TrackRecordRow {
  label: string;
  cases?: number | null;
  open?: number | null;            // trades still running: not enough candles yet to know
  win_rate?: number | null;
  range?: [number | null, number | null] | null;
  expectancy_r?: number | null;
  verdict?: string | null;
}

/** What the MarketStrategyBoard Backtest add-on returns (GET /api/plugins/backtest/track-record). */
export interface TrackRecordResult {
  summary: string;
  updating?: boolean;   // the answer from before the last refresh, while the new one is worked out
  rows?: TrackRecordRow[];
  rules?: string;
  /** Pattern strategies: results split into thirds by each quality metric (lowest/middle/highest). */
  by_quality?: { metric: string; buckets: (TrackRecordRow & { range: [number, number] })[] }[];
}

type StatsQuery = { strategy: string; pair: string; timeframe: string; signal: string };

export interface StrengthRow {
  currency: string;
  values: (number | null)[];
}

export interface Strength {
  method: Method;
  as_of: string | null;
  timeframes: string[];
  rows: StrengthRow[];
}

export type Verdict =
  | "filters agree"
  | "mixed"
  | "filters against"
  | "no filters";

/** One part of what produced a signal: its trigger, or a filter it was checked against. */
export interface Component {
  kind: "trigger" | "filter" | "pattern";
  name?: string;
  condition?: string;
  timeframe?: string | null;
  left?: number | null;
  right?: number | null;
  value?: number | null;
  passed?: boolean;
  ignored?: string;               // e.g. "no news": the filter couldn't be checked, so it didn't count
  counts?: boolean;                     // false: shown for information, not counted in the verdict
  note?: string;
  pattern?: {                           // pattern triggers: the pattern that fired
    name: string;
    metrics: Record<string, number | string>;
    target: number | null;
    quality?: Record<string, Record<string, number | string | null>>;   // grouped: accuracy, clarity, ...
    percentiles?: Record<string, number>;   // 0-100 vs the same pattern type on the same timeframe, all pairs
    percentile_of?: string;
  };
}

/** Where the stop and target go (from the strategy's exits) and how big to trade (from [risk] settings). */
export interface TradePlan {
  entry: number; stop: number; target: number;
  stop_pips: number; target_pips: number; reward_risk: number | null;
  account_currency: string; risk_percent: number; balance: number;
  risk_money: number; pip_value_per_lot: number | null; lots: number | null; reward_money: number | null;
  warning: string | null;
}

export interface Signal {
  strategy: string;
  time: string;
  close_time: string;
  pair: string;
  timeframe: string;
  signal: string;
  direction: 1 | -1;
  side: "BUY" | "SELL";
  style: "momentum" | "reversal";
  detail: string;
  verdict: Verdict;
  close: number | null;
  atr_pips: number | null;
  gap: number | null;
  gap_htf: number | null;
  score: number | null;
  components: Component[];
  plan?: TradePlan | null;
}

export interface Signals {
  method: Method;
  bars: number;
  as_of: string | null;
  count: number;
  signals: Signal[];
}

export interface ChartPanel {
  id: string;                    // "price", or an indicator like "RSI(14)"
  levels: number[];              // horizontal lines: trigger/filter levels, plus the centre
  bounds: [number, number] | null;
}

export interface ChartSeries {
  ref: string;                   // e.g. "EMA(50)", "Bollinger(20,2).lower"
  panel: string;
  kind: "oscillator" | "price" | "paired" | "neutral";
  emphasis?: boolean;            // used by a condition / chosen by the user (drawn bold); false = context
  values: (number | null)[];
}

export interface ChartMarker {
  time: string;
  strategy: string;
  signal: string;
  side: "BUY" | "SELL";
  detail: string;
  price: number | null;
}

/** For each candle on screen: would this filter have passed for the signal's side? (null = no data) */
export interface ChartFilter {
  label: string;
  timeframe: string;
  passed: (boolean | null)[];
}

/** A confirmed chart pattern in the shared drawing format (every family uses it). Sizes in ATR. */
export interface ChartPattern {
  name: string;                         // "Head and shoulders", "Bullish Gartley", "Rising wedge breakout down"
  side: 1 | -1;
  fired: string;
  points: [string, number][];           // the swing points, in order
  lines: [[string, number], [string, number]][];   // necklines / trend lines
  target: number | null;
  metrics: Record<string, number | string>;
}

export interface Chart {
  pair: string;
  timeframe: string;
  step_minutes: number;
  candles: { time: string[]; open: number[]; high: number[]; low: number[]; close: number[];
             // the bid and ask candles, where the source has them (Kept #203: the Mid / Bid / Ask switch)
             bid?: { open: number[]; high: number[]; low: number[]; close: number[] };
             ask?: { open: number[]; high: number[]; low: number[]; close: number[] } };
  panels: ChartPanel[];
  series: ChartSeries[];
  signals: ChartMarker[];
  filters: ChartFilter[];
  patterns: ChartPattern[];
  zones?: ChartFilter[];                // filter regions asked for with `zones`
  news?: NewsStory[];                   // from Market Mood Board, when it's running
  events?: CalendarEvent[];             // scheduled releases (Market Mood Board's official calendar)
}

/** A headline about either currency of the pair, placed at when Market Mood Board first had it. */
export interface NewsStory {
  time: string;
  title: string;
  url: string | null;
  source: string | null;
  side: "base" | "quote" | null;
  currency: string | null;
  effect: number | null;                // + good for the pair (for buying it), - bad
  neutral: number | null;
  backlog: boolean;                     // already in the feed when first read: its time isn't live
  cluster?: number | null;              // Market Mood Board v0.5: the story; copies are folded into one
  articles?: number;                    // copies of this story
  sources?: number;                     // how many sources carried it
}

/** One entry of the engine's indicator registry (GET /api/indicators). */
export interface IndicatorInfo {
  name: string;
  description: string;
  kind: "oscillator" | "price" | "paired" | "neutral";
  params: Record<string, number>;
  param_help?: Record<string, string>;   // what each setting means (Kept #88)
  outputs: string[];
  bounds: [number, number] | null;
  pattern: boolean;               // drawn as shapes on the candles
}

/** A strategy file: what the builder edits and export/import use. */
export interface StrategyFile {
  id: string;
  name: string;
  description?: string;
  enabled?: boolean;
  format_version?: number;
  triggers: Record<string, unknown>[];
  filters: Record<string, unknown>[];
  exits: { stop?: Record<string, number | string>; target?: Record<string, number | string>;
           when?: string;              // when: an exit signal (written for buys, mirrored for sells)
           stop_mode?: string };       // how the stop behaves in the rollover/news window (Backtest add-on)
  timeframes?: string[];
  pairs?: string[];                    // a find keeps to the instruments it was found on (Kept #81)
  found?: { on?: string; start?: string; cutoff?: string; end?: string; stop_mode?: string } | null;
  index?: number;                      // set once by the board, never edited (Kept #89)
  created?: string;
  trigger_logic?: "any" | "all";       // all = every trigger within trigger_within candles (confluence)
  trigger_within?: number;
}

export interface StrategyInfo extends StrategyFile {
  builtin: boolean;
  error?: string;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let detail = "";
    try { detail = (await res.json())?.detail ?? ""; } catch { /* not JSON */ }
    throw new Error(typeof detail === "string" && detail ? detail : `${res.status} ${res.statusText} for ${path}`);
  }
  return res.json() as Promise<T>;
}

export interface SpreadRow { pair: string; pips: (number | null)[]; median: number; worst_hour: number;
  worst_ratio: number | null; candles: number }
export interface SpreadProfile { hours: number[]; rows: SpreadRow[]; timezone: string; rollover_hour: number }

export const api = {
  spreads: () => request<SpreadProfile>("/api/spreads"),
  status: () => request<Status>("/api/status"),
  strength: (method: Method) => request<Strength>(`/api/strength?method=${method}`),
  signals: (method: Method, bars: number) =>
    request<Signals>(`/api/signals?method=${method}&bars=${bars}`),
  chart: (pair: string, tf: string, opts: { bars?: number; end?: string; conditions?: string[];
                                            side?: "BUY" | "SELL"; strategy?: string; method?: string;
                                            refs?: string[]; zones?: string[]; focus?: string;
                                            patternOrder?: number } = {}) => {
    const q = new URLSearchParams({ tf, bars: String(opts.bars ?? 300) });
    if (opts.end) q.set("end", opts.end);
    if (opts.side) q.set("side", opts.side);
    if (opts.strategy) q.set("strategy", opts.strategy);
    if (opts.method) q.set("method", opts.method);
    for (const c of opts.conditions ?? []) q.append("conditions", c);
    for (const r of opts.refs ?? []) q.append("refs", r);
    for (const z of opts.zones ?? []) q.append("zones", z);
    if (opts.focus) q.set("focus", opts.focus);
    if (opts.patternOrder) q.set("pattern_order", String(opts.patternOrder));
    return request<Chart>(`/api/chart/${pair}?${q}`);
  },
  strategies: () => request<{ strategies: StrategyInfo[] }>("/api/strategies"),
  strategy: (id: string) => request<StrategyFile>(`/api/strategies/${encodeURIComponent(id)}`),
  strategyName: () => request<{ name: string; id: string }>("/api/strategies/new-name"),
  saveStrategy: (body: { strategy: StrategyFile; overwrite?: boolean; keep_both?: boolean }) =>
    request<StrategyFile>("/api/strategies", { method: "POST", headers: { "Content-Type": "application/json" },
                                               body: JSON.stringify(body) }),
  deleteStrategy: (id: string) =>
    request<{ deleted: string }>(`/api/strategies/${encodeURIComponent(id)}`, { method: "DELETE" }),
  indicators: () => request<{ indicators: IndicatorInfo[] }>("/api/indicators"),
  strategyStats: (q: StatsQuery) => request<StrategyStats>(`/api/strategy-stats?${new URLSearchParams(q)}`),
  trackRecord: (q: StatsQuery) =>
    request<TrackRecordResult>(`/api/plugins/backtest/track-record?${new URLSearchParams(q)}`),
  refresh: () => request<{ refreshing: boolean }>("/api/refresh", { method: "POST" }),
};

/** A scheduled release from Market Mood Board's official calendar. */
export interface CalendarEvent {
  key: string; source: string; currency: string; kind: string; title: string;
  time: string; impact: "high" | "medium"; time_known: boolean; url: string;
}
