// Wording and helpers about a signal, shared by the signal list and the signal detail card.
import type { Component, Signal, Verdict } from "./api";
import { signed } from "./format";

export const VERDICT_TONE: Record<Verdict, "good" | "neutral" | "warn"> = {
  "trend agrees": "good",
  "pullback in trend": "good",
  mixed: "neutral",
  "no higher tf": "neutral",
  "against trend": "warn",
  "counter-trend": "warn",
};

export const VERDICT_WHY: Record<Verdict, string> = {
  "trend agrees":
    "A momentum signal, and currency strength points the same way on this timeframe and the next one up.",
  "pullback in trend":
    "A reversal signal against the short-term move, but the higher timeframe's strength backs it: a dip within a trend.",
  mixed: "Currency strength agrees on one timeframe but not the other.",
  "no higher tf": "A weekly signal: there's no higher timeframe to check it against.",
  "against trend": "A momentum signal while currency strength points the other way on both timeframes.",
  "counter-trend":
    "A reversal signal with the higher timeframe also against it: trying to catch a turn against the trend.",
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
    return `Currency strength agrees (${pair.slice(0, 3)} vs ${pair.slice(3)})`;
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
  const f = filtersOf(s);
  return [f.filter((c) => c.passed).length, f.length];
}
