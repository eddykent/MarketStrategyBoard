import { useEffect, useState } from "react";
import { api, type SpreadProfile as Profile } from "../api";

/** Typical spread per pair and hour (New York time), coloured by how many times the pair's normal it is. */
export function SpreadProfile({ version }: { version: string | null }) {
  const [data, setData] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { if (open) api.spreads().then(setData).catch((e) => setError(String(e.message ?? e))); }, [open, version]);

  const tint = (ratio: number) => {
    const pct = Math.round(Math.min(Math.max(ratio - 1, 0) / 3, 1) * 85);
    return pct ? `color-mix(in srgb, var(--neg) ${pct}%, var(--surface))` : undefined;
  };
  // New York hour -> UK hour for the column titles (both observe daylight saving, almost always 5h apart)
  const uk = (h: number) => `${String((h + 5) % 24).padStart(2, "0")}`;

  return (
    <section className="card">
      <div className="card-head">
        <h2>
          <button className="link" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "▾" : "▸"} Spreads by hour
          </button>
        </h2>
        <p className="muted small">
          Typical (median) spread in pips, from a year of real bid/ask candles. Red = several times the pair's normal.
          The 17:00 New York rollover (22:00 UK) is the spread chaos.
        </p>
      </div>
      {!open ? null : error ? <p className="small warn-text">{error}</p> : !data ? <p className="empty">Loading…</p>
        : data.rows.length === 0 ? (
          <p className="empty">No bid/ask prices stored yet. Run <code>python -m marketstrategyboard spreads backfill</code>.</p>
        ) : (
          <div className="table-scroll">
            <table className="heatmap spreads">
              <thead>
                <tr>
                  <th scope="col">NY<br /><span className="muted">UK</span></th>
                  {data.hours.map((h) => (
                    <th key={h} scope="col" className={h === data.rollover_hour ? "rollover" : undefined}>
                      {String(h).padStart(2, "0")}<br /><span className="muted">{uk(h)}</span></th>
                  ))}
                  <th scope="col">normal</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((r) => (
                  <tr key={r.pair}>
                    <th scope="row">{r.pair}</th>
                    {r.pips.map((v, h) => (
                      <td key={h} style={{ background: v === null ? undefined : tint(v / r.median) }}
                          title={v === null ? `${r.pair} ${h}:00 NY: no data` :
                            `${r.pair} ${String(h).padStart(2, "0")}:00 NY: ${v} pips (${(v / r.median).toFixed(1)}x normal)`}>
                        {v === null ? "–" : v >= 10 ? v.toFixed(0) : v.toFixed(1)}
                      </td>
                    ))}
                    <td className="muted">{r.median.toFixed(1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </section>
  );
}
