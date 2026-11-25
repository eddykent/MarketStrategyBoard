// Wording and helpers about a signal, shared by the signal list and the signal detail card.
import type { Component, Signal, Verdict } from "./api";
import { signed } from "./format";

export const VERDICT_TONE: Record<Verdict, "good" | "neutral" | "warn"> = {
  "filters agree": "good",
  mixed: "neutral",
  "filters against": "warn",
  "no filters": "neutral",
};

export const VERDICT_WHY: Record<Verdict, string> = {
  "filters agree": "Every filter that counts passed.",
  mixed: "At least half of the filters that count passed.",
  "filters against": "Fewer than half of the filters that count passed.",
  "no filters": "Nothing to check it against.",
};

/** A stable key for a signal (the same fields as the signal log's unique key). */
export const signalKey = (s: Signal) => `${s.strategy}|${s.time}|${s.pair}|${s.timeframe}|${s.signal}`;

// Everything a signal was checked against, in one list. Currency strength is just one kind of
// filter, so nothing here is specific to forex (ready for stocks later).

export function filtersOf(s: Signal): Component[] {
  return s.components.filter((c) => c.kind === "filter");
}

export function filterLabel(c: Component, pair: string): string {
  if (c.name === "currency strength") {
    // which strength it was (Edward, 2026-11-25): computed here from RSI or Stochastic across each currency's pairs,
    // not from news (Market Mood Board) or a forecast
    const m = (c as Component & { method?: string; timeframe?: string });
    const how = m.method === "stoch" ? "Stochastic" : m.method === "rsi" ? "RSI" : m.method ?? "";
    return `Currency strength agrees (${pair.slice(0, 3)} vs ${pair.slice(3)}${how ? `, ${how}-based` : ""}`
      + `${m.timeframe ? ` on ${m.timeframe}` : ""})`;
  }
  return c.condition ?? c.name ?? "filter";
}

export function filterValue(c: Component): string {
  if (c.name === "currency strength") return c.value == null ? "no data" : `gap ${signed(c.value, 1)}`;
  if (c.left == null) return "no data";
  const fmt = (v: number) => (Math.abs(v) >= 1000 || Math.abs(v) < 0.01 ? v.toPrecision(5) : String(+v.toFixed(5)));
  return c.right == null ? fmt(c.left) : `${fmt(c.left)} vs ${fmt(c.right)}`;
}

export function passedCount(s: Signal): [number, number] {
  const f = filtersOf(s).filter((c) => c.counts !== false);   // shown-only checks don't count
  return [f.filter((c) => c.passed).length, f.length];
}
