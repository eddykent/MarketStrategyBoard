import { useEffect, useRef, useState } from "react";

const EXAMPLES = ["close above EMA(200)", "RSI(14) below 30", "Aroon(25).up above 70", "ATR(14) rising 3",
                  "MACD(12,26,9).hist above 0"];

interface Props {
  zones: string[];                    // "condition @ timeframe"
  onChange: (zones: string[]) => void;
  timeframes: string[];
}

/** Filter regions: shade the chart wherever a condition holds, on this timeframe or another one. */
export function ZonePicker({ zones, onChange, timeframes }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [cond, setCond] = useState("close above EMA(200)");
  const [tf, setTf] = useState("same");

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    const onClick = (e: MouseEvent) => { if (e.target === d) d.close(); };
    d.addEventListener("click", onClick);
    return () => d.removeEventListener("click", onClick);
  }, []);

  const add = () => {
    const text = cond.trim();
    if (!text) return;
    const z = tf === "same" ? text : `${text} @ ${tf}`;
    if (!zones.includes(z)) onChange([...zones, z]);
    dialog.current?.close();
  };

  return (
    <div className="indicator-badges">
      <span className="muted small group-label">Filter regions</span>
      {zones.map((z) => (
        <span key={z} className="badge zone">
          <code>{z}</code>
          <button aria-label={`Remove ${z}`} title="Remove" onClick={() => onChange(zones.filter((x) => x !== z))}>✕</button>
        </span>
      ))}
      <button className="badge add" onClick={() => dialog.current?.showModal()}>+ Add filter region</button>

      <dialog ref={dialog} className="modal" aria-labelledby="zone-title">
        <form onSubmit={(e) => { e.preventDefault(); add(); }}>
          <h3 id="zone-title">Add a filter region</h3>
          <p className="small muted">
            Shades the chart wherever a condition holds, written like a strategy filter. Another timeframe only
            uses its candles that had already closed. (News events will be able to make regions later.)
          </p>
          <div className="picker-form">
            <label>
              Condition
              <input value={cond} onChange={(e) => setCond(e.target.value)} spellCheck={false} />
            </label>
            <label>
              Timeframe
              <select value={tf} onChange={(e) => setTf(e.target.value)}>
                <option value="same">same as the chart</option>
                <option value="next">next one up</option>
                <option value="next2">two up</option>
                {timeframes.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </label>
            <p className="small">
              Examples:{" "}
              {EXAMPLES.map((ex, i) => (
                <span key={ex}>{i > 0 && <span className="muted"> · </span>}
                  <button type="button" className="link small" onClick={() => setCond(ex)}>{ex}</button></span>
              ))}
            </p>
            <p className="small muted">
              Ops: above, below, crosses_above, crosses_below, rising N, falling N, between A and B. Compare with a number or another
              series, e.g. <code>close above Bollinger(20,2).upper</code>.
            </p>
          </div>
          <div className="modal-actions">
            <button type="button" className="link" onClick={() => dialog.current?.close()}>Cancel</button>
            <button type="submit" className="primary" disabled={!cond.trim()}>Add</button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
