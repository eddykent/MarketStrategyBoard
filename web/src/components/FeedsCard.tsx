import { useEffect, useState } from "react";

interface PerPair { pair: string; latest: number | null; last_value_at: string | null; coverage: number }
interface Field {
  column: string; filter: string; source: string; coverage: number; pairs_now: number; pairs: number;
  missing_now: string[]; not_available: string[]; min: number | null; median: number | null; max: number | null;
  state: "ok" | "patchy" | "empty"; per_pair: PerPair[];
}
interface Feeds {
  days: number; fields: Field[];
  sources: { url?: string; last_error?: string | null; lag_minutes?: number; news?: string;
             cached?: { what: string; age_s: number; ok: boolean }[] };
}

const fmt = (v: number | null) => (v === null ? "–" : Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2));

/** What the outside-data filters receive: spot an empty or patchy feed before trusting a backtest. */
export function FeedsCard({ version, inDialog = false }: { version: string | null; inDialog?: boolean }) {
  // in the Data feeds dialog it opens straight away, without its own heading (UI review 2026-12-01: the dialog
  // showed a second, collapsed "Data feeds" that needed another click)
  const [open, setOpen] = useState(inDialog);
  const [data, setData] = useState<Feeds | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [show, setShow] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    fetch("/api/feeds").then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.detail ?? r.statusText); return j; })
      .then((d) => { setData(d); setError(null); }).catch((e: Error) => setError(e.message));
  }, [open, version]);
  const bad = data?.fields.filter((f) => f.state !== "ok").length ?? 0;
  return (
    <section className={inDialog ? "" : "card"}>
      <div className="card-head">
        {!inDialog && <h2><button className="link" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {open ? "▾" : "▸"} Data feeds</button></h2>}
        <span className="muted small">what the news, positioning and macro filters receive
          {data && ` · ${bad ? `${bad} need a look` : "all filled in"}`}</span>
      </div>
      {open && (error ? <p className="small warn-text">{error}</p> : !data ? <p className="empty">Checking…</p> : (
        <>
          <table className="table small">
            <thead><tr><th>Filter</th><th>Source</th><th className="num">Filled ({data.days} d)</th>
              <th className="num">Pairs now</th><th className="num">Min</th><th className="num">Median</th>
              <th className="num">Max</th><th /></tr></thead>
            <tbody>
              {data.fields.map((f) => (
                <tr key={f.column} className={f.state === "ok" ? undefined : "warn-row"}>
                  <td><code>{f.filter}</code></td><td className="muted">{f.source}</td>
                  <td className="num">{Math.round(f.coverage * 100)}%</td>
                  <td className="num" title={[f.missing_now.length ? `No value now: ${f.missing_now.join(", ")}` : "",
                      f.not_available.length ? `Not available for: ${f.not_available.join(", ")}` : ""].filter(Boolean).join(" · ") || undefined}>
                    {f.pairs_now}/{f.pairs}{f.not_available.length > 0 && <span className="muted"> of {f.pairs + f.not_available.length}</span>}</td>
                  <td className="num">{fmt(f.min)}</td><td className="num">{fmt(f.median)}</td><td className="num">{fmt(f.max)}</td>
                  <td><span className={`pill ${f.state}`}>{f.state}</span>{" "}
                    <button className="link small" onClick={() => setShow(show === f.column ? null : f.column)}>
                      {show === f.column ? "hide" : "per pair"}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {show && (() => {
            const f = data.fields.find((x) => x.column === show)!;
            return (
              <div className="feeds-pairs">
                <h4>{f.filter} <span className="muted small">latest value per pair, and how much of the week it covers</span></h4>
                <div className="pair-grid">
                  {f.per_pair.map((p) => (
                    <span key={p.pair} className={p.latest === null ? "warn-text" : undefined}
                          title={p.last_value_at ? `last value at ${p.last_value_at}` : "no value in the window"}>
                      {p.pair} <b>{fmt(p.latest)}</b> <span className="muted">{Math.round(p.coverage * 100)}%</span>
                    </span>
                  ))}
                </div>
              </div>
            );
          })()}
          <p className="muted small">
            Market Mood Board {data.sources.url ?? ""}{data.sources.news ? `: ${data.sources.news}` : ""}
            {data.sources.lag_minutes !== undefined && ` · news counts ${data.sources.lag_minutes} min after it's known`}
            {data.sources.last_error ? <span className="warn-text"> · last error: {data.sources.last_error}</span> : " · no errors"}
            {data.sources.cached && ` · ${data.sources.cached.filter((c) => !c.ok).length} of ${data.sources.cached.length} fetches failed`}
          </p>
        </>
      ))}
    </section>
  );
}
