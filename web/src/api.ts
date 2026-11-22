// Types and fetch helpers for the FXBoard API (see fxboard/api/app.py).

export type Method = "rsi" | "stoch";

export interface Status {
  version: string;
  provider: string;
  base_timeframe: string;
  timeframes: string[];
  pairs_loaded: number;
  pairs_total: number;
  data_until: string | null;
  last_refresh: string | null;
  next_refresh: string | null;
  refreshing: boolean;
  last_error: string | null;
  failed_pairs: string[];
}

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
  | "trend agrees"
  | "pullback in trend"
  | "mixed"
  | "no higher tf"
  | "against trend"
  | "counter-trend";

export interface Signal {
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
}

export interface Signals {
  method: Method;
  bars: number;
  as_of: string | null;
  count: number;
  signals: Signal[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText} for ${path}`);
  return res.json() as Promise<T>;
}

export const api = {
  status: () => request<Status>("/api/status"),
  strength: (method: Method) => request<Strength>(`/api/strength?method=${method}`),
  signals: (method: Method, bars: number) =>
    request<Signals>(`/api/signals?method=${method}&bars=${bars}`),
  refresh: () => request<{ refreshing: boolean }>("/api/refresh", { method: "POST" }),
};
