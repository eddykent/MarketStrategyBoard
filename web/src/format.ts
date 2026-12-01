// Display helpers. Times are shown in the viewer's own time zone.

const dayTime = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

export function when(iso: string | null): string {
  return iso ? dayTime.format(new Date(iso)) : "–";
}

export function signed(v: number | null, digits = 0): string {
  if (v === null || Number.isNaN(v)) return "–";
  const s = v.toFixed(digits);
  return v > 0 ? `+${s}` : s;
}

export function ago(iso: string | null, now: number): string {
  if (!iso) return "never";
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export function countdown(iso: string | null, now: number): string {
  if (!iso) return "–";
  const s = Math.max(0, Math.round((new Date(iso).getTime() - now) / 1000));
  if (s === 0) return "due now";
  const m = Math.floor(s / 60);
  // "in 13m 05s", not "13:05", which read like a time of day (UI review 2026-12-01)
  return m ? `in ${m}m ${String(s % 60).padStart(2, "0")}s` : `in ${s}s`;
}

/** Strength heat: -100..+100 to a CSS background mixing towards the positive or negative colour. */
export function heat(v: number | null): string | undefined {
  if (v === null) return undefined;
  const pct = Math.round(Math.min(Math.abs(v) / 60, 1) * 85);
  const tone = v >= 0 ? "var(--pos)" : "var(--neg)";
  return `color-mix(in srgb, ${tone} ${pct}%, var(--surface))`;
}
