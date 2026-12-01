import { useEffect, useState } from "react";
import { label } from "../instruments";

interface LeadLag { leader: string; follower: string; lag: number; r: number; n: number; notable: boolean }
interface Corr { timeframe: string; bars: number; from: string | null; to: string | null; significance: number;
  most_correlated: { a: string; b: string; r: number }[]; lead_lag: LeadLag[] }

/** Which pairs move together, and does any pair's move reliably come BEFORE another's? */
export function CorrelationsCard({ version }: { version: string | null }) {
  const [open, setOpen] = useState(false);
  const [tf, setTf] = useState("1h");
  const lag = 10;                 // every lag up to 10, fetched only when the card is opened (Edward, 2026-11-25)
  const [data, setData] = useState<Corr | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setData(null); setError(null);
    fetch("/api/correlations?" + new URLSearchParams({ tf, bars: "3000", lag: String(lag), top: "15" }).toString())
      .then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.detail ?? r.statusText); return j; })
      .then(setData).catch((e: Error) => setError(e.message));
  }, [open, tf, version]);
  const anyNotable = data?.lead_lag.some((d) => d.notable);
  return (
    // full width once open: its two tables were squeezed into the left column beside an empty space (UI review 2026-12-01)
    <section className={open ? "card wide" : "card"}>
      <div className="card-head">
        <h2>
          <button className="link" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "▾" : "▸"} Correlations and lead-lag
          </button>
        </h2>
        {open && (
          <div className="segmented" role="group" aria-label="Correlation timeframe">
            {["15m", "1h", "4h", "D"].map((t) => <button key={t} aria-pressed={tf === t} onClick={() => setTf(t)}>{t}</button>)}
          </div>
        )}
      </div>
      {!open ? null : error ? <p className="small warn-text">{error}</p> : !data ? <p className="empty">Working it out…</p> : (
        <div className="corr-grid">
          <div>
            <h4>Move together <span className="muted small">same candle</span></h4>
            <table className="table small">
              <tbody>
                {data.most_correlated.map((d) => (
                  <tr key={d.a + d.b}><td>{label(d.a)} · {label(d.b)}</td><td className="num">{d.r > 0 ? "+" : ""}{d.r.toFixed(2)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <div>
            <h4>Lead-lag <span className="muted small">leader's move k candles earlier → follower's move now
              (on {data.timeframe} candles, every lag from 1 to {lag}: lag 1 = the previous candle)</span></h4>
            <table className="table small">
              <tbody>
                {data.lead_lag.map((d) => (
                  <tr key={d.leader + d.follower + d.lag} className={d.notable ? "best" : undefined}>
                    <td>{label(d.leader)} → {label(d.follower)}</td><td className="muted">lag {d.lag}</td>
                    <td className="num">{d.r > 0 ? "+" : ""}{d.r.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="small">{anyNotable
              ? "Highlighted rows pass the significance line, corrected for how many combinations were tried."
              : `Nothing passes the corrected significance line (|r| > ${data.significance}): no reliable lead-lag on ${data.timeframe}.`}</p>
          </div>
          <p className="muted small corr-foot">{data.bars.toLocaleString()} {data.timeframe} candles of returns
            {data.from && ` (${data.from.slice(0, 10)} to ${data.to?.slice(0, 10)})`}.</p>
        </div>
      )}
    </section>
  );
}
