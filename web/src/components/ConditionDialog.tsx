import { useEffect, useMemo, useRef, useState } from "react";
import { api, type IndicatorInfo } from "../api";

// Build a condition ("RSI(14) crosses_below 30") by choosing things instead of typing them.
// The text the engine reads is still what gets saved, and it's always shown, so nothing is hidden.

const FIELDS = ["close", "open", "high", "low"];
const OPS: { op: string; label: string }[] = [
  { op: "crosses_above", label: "crosses above" },
  { op: "crosses_below", label: "crosses below" },
  { op: "above", label: "is above" },
  { op: "below", label: "is below" },
  { op: "rising", label: "is rising" },
  { op: "falling", label: "is falling" },
  { op: "between", label: "is between" },
];
const TREND = new Set(["rising", "falling"]);
const PATTERN_CONFIRMS = "crosses_above 0.5";   // a pattern output is 1 on the candle it confirms

/** One side of a condition: price, an indicator output, or a pattern; optionally N candles ago. */
interface Series { name: string; params: Record<string, number>; output: string; ago: number }

let catalogueCache: Promise<IndicatorInfo[]> | null = null;
function catalogue(): Promise<IndicatorInfo[]> {
  catalogueCache ??= api.indicators().then((r) => r.indicators).catch((e) => { catalogueCache = null; throw e; });
  return catalogueCache;
}

export function seriesText(s: Series, cat: IndicatorInfo[]): string {
  const ago = s.ago > 0 ? `[${s.ago}]` : "";
  if (FIELDS.includes(s.name)) return s.name + ago;
  const ind = cat.find((i) => i.name === s.name);
  if (!ind) return s.name + ago;
  const args = Object.keys(ind.params).map((k) => String(Number(s.params[k] ?? ind.params[k]))).join(",");
  return `${ind.name}(${args})` + (ind.outputs.length > 1 ? `.${s.output || ind.outputs[0]}` : "") + ago;
}

/** Read "MACD(12,26,9).hist[1]" back into its parts (best effort; null if it isn't recognised). */
function parseSeries(text: string, cat: IndicatorInfo[]): Series | null {
  const m = /^([A-Za-z_]\w*)(?:\(([^)]*)\))?(?:\.(\w+))?(?:\[(\d+)\])?$/.exec(text.trim());
  if (!m) return null;
  const [, name, args, output, ago] = m;
  if (FIELDS.includes(name)) return { name, params: {}, output: "", ago: Number(ago ?? 0) };
  const ind = cat.find((i) => i.name.toLowerCase() === name.toLowerCase());
  if (!ind) return null;
  const vals = (args ?? "").split(",").filter((x) => x.trim() !== "").map(Number);
  const params = Object.fromEntries(Object.keys(ind.params).map((k, i) => [k, vals[i] ?? ind.params[k]]));
  return { name: ind.name, params, output: output ?? ind.outputs[0], ago: Number(ago ?? 0) };
}

function defaultSeries(name: string, cat: IndicatorInfo[]): Series {
  const ind = cat.find((i) => i.name === name);
  return { name, params: ind ? { ...ind.params } : {}, output: ind?.outputs[0] ?? "", ago: 0 };
}

/** Choose price / indicator / pattern, its settings, its output and how many candles ago. */
function SeriesPicker({ value, onChange, cat, allowPatterns }: {
  value: Series; onChange: (s: Series) => void; cat: IndicatorInfo[]; allowPatterns: boolean;
}) {
  const ind = cat.find((i) => i.name === value.name);
  const groups: [string, IndicatorInfo[]][] = [
    ["Oscillators (own scale)", cat.filter((i) => !i.pattern && i.kind === "oscillator")],
    ["On the price chart", cat.filter((i) => !i.pattern && i.kind === "price")],
    ["Other indicators", cat.filter((i) => !i.pattern && (i.kind === "paired" || i.kind === "neutral"))],
    ...(allowPatterns ? [["Chart patterns", cat.filter((i) => i.pattern)] as [string, IndicatorInfo[]]] : []),
  ];
  return (
    <div className="series-picker">
      <select value={value.name} onChange={(e) => onChange(defaultSeries(e.target.value, cat))}>
        <optgroup label="Price">{FIELDS.map((f) => <option key={f} value={f}>{f} price</option>)}</optgroup>
        {groups.filter(([, l]) => l.length).map(([g, list]) => (
          <optgroup key={g} label={g}>{list.map((i) => <option key={i.name} value={i.name}>{i.name}</option>)}</optgroup>
        ))}
      </select>
      {ind && Object.entries(ind.params).map(([k, d]) => (
        <label key={k} className="param" title={ind.param_help?.[k] ? `${ind.param_help[k]} Default ${d}.` : undefined}>
          <span className="param-name">{k}{ind.param_help?.[k] ? <span className="help-dot" aria-hidden="true">?</span> : null}</span>
          <input type="number" step="any" value={value.params[k] ?? d}
                 onChange={(e) => onChange({ ...value, params: { ...value.params, [k]: Number(e.target.value) } })} />
        </label>
      ))}
      {ind && ind.outputs.length > 1 && (
        <label className="param">line
          <select value={value.output} onChange={(e) => onChange({ ...value, output: e.target.value })}>
            {ind.outputs.map((o) => <option key={o} value={o}>{o}</option>)}
          </select>
        </label>
      )}
      {!ind?.pattern && (
        <label className="param" title="0 = the signal's own candle; 1 = the candle before it">candles ago
          <input type="number" min={0} max={50} value={value.ago}
                 onChange={(e) => onChange({ ...value, ago: Math.max(0, Number(e.target.value)) })} />
        </label>
      )}
      {ind && <p className="muted small hint">{ind.description}{ind.bounds ? ` Ranges ${ind.bounds[0]} to ${ind.bounds[1]}.` : ""}</p>}
    </div>
  );
}

interface FieldProps {
  value: string;
  onChange: (text: string) => void;
  disabled?: boolean;
  allowPatterns?: boolean;
  mode?: "condition" | "series";        // "series": just pick a line (e.g. an indicator-based stop)
  placeholder?: string;
}

/** A condition shown in plain English, with a dialog to build or change it (and an expert text box). */
export function ConditionField({ value, onChange, disabled, allowPatterns = true, mode = "condition", placeholder }: FieldProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [cat, setCat] = useState<IndicatorInfo[] | null>(null);
  const [left, setLeft] = useState<Series>({ name: "RSI", params: { n: 14 }, output: "value", ago: 0 });
  const [op, setOp] = useState("crosses_below");
  const [rightKind, setRightKind] = useState<"number" | "series">("number");
  const [rightNum, setRightNum] = useState("30");
  const [upperNum, setUpperNum] = useState("60");        // "between": the high bound (rightNum is the low)
  const [right, setRight] = useState<Series>({ name: "EMA", params: { n: 50 }, output: "value", ago: 0 });
  const [bars, setBars] = useState(1);
  const [typing, setTyping] = useState(false);
  const [check, setCheck] = useState<{ ok: boolean; describe?: string; mirrored?: string; error?: string } | null>(null);

  useEffect(() => { catalogue().then(setCat).catch(() => setCat([])); }, []);

  const leftInd = cat?.find((i) => i.name === left.name);
  const isPattern = !!leftInd?.pattern;

  const text = useMemo(() => {
    if (!cat) return value;
    const l = seriesText(left, cat);
    if (mode === "series") return l;
    if (isPattern) return `${l} ${PATTERN_CONFIRMS}`;
    if (TREND.has(op)) return `${l} ${op}${bars > 1 ? ` ${bars}` : ""}`;
    if (op === "between") return `${l} between ${rightNum.trim() || "0"} and ${upperNum.trim() || "0"}`;
    return `${l} ${op} ${rightKind === "number" ? (rightNum.trim() || "0") : seriesText(right, cat)}`;
  }, [cat, left, op, rightKind, rightNum, upperNum, right, bars, isPattern, mode, value]);

  // Ask the engine whether it understands the current text (shown as you build it). Closed, that's the saved
  // value: until 2026-11-29 it was the dialog's default choice, so the summary could describe a different
  // condition from the one saved (Kept #80: a Bat harmonic exit didn't show).
  const [editing, setEditing] = useState(false);
  const shown = editing && !typing ? text : value;
  useEffect(() => {
    if (!shown || mode === "series") { setCheck(null); return; }
    const t = setTimeout(() => {
      fetch(`/api/conditions/check?text=${encodeURIComponent(shown)}`).then((r) => r.json()).then(setCheck).catch(() => setCheck(null));
    }, 250);
    return () => clearTimeout(t);
  }, [shown, mode]);

  /** Load the current text into the dialog's choices. */
  const open = () => {
    if (!cat) return;
    setTyping(false);
    setEditing(true);
    const words = value.trim().split(/\s+/);
    const at = words.findIndex((w) => OPS.some((o) => o.op === w));
    const l = parseSeries(mode === "series" ? value : at > 0 ? words.slice(0, at).join(" ") : "", cat);
    if (l) setLeft(l);
    if (at > 0) {
      setOp(words[at]);
      const rest = words.slice(at + 1).join(" ");
      if (TREND.has(words[at])) setBars(Number(rest) || 1);
      else if (words[at] === "between") {
        const [lo, hi] = rest.split(/\s+/).filter((w) => w.toLowerCase() !== "and");
        if (lo !== undefined) setRightNum(lo);
        if (hi !== undefined) setUpperNum(hi);
      }
      else if (rest && !isNaN(Number(rest))) { setRightKind("number"); setRightNum(rest); }
      else { const r = parseSeries(rest, cat); if (r) { setRightKind("series"); setRight(r); } }
    }
    dialog.current?.showModal();
  };

  const useIt = () => { onChange(text); dialog.current?.close(); };

  // Quick levels for oscillators with known ranges (e.g. RSI: 20, 30, 50, 70, 80).
  const quick = leftInd?.bounds ? (() => {
    const [lo, hi] = leftInd.bounds!;
    return [0.2, 0.3, 0.5, 0.7, 0.8].map((f) => +(lo + f * (hi - lo)).toFixed(2));
  })() : [];

  return (
    <span className="condition-field">
      <button type="button" className="condition-summary" onClick={open} disabled={disabled || !cat}
              title={disabled ? value : "Click to change"}>
        {value ? <><span className="cond-words">{check?.ok && check.describe && !typing ? check.describe : value.replace(/_/g, " ")}</span>
                   {!disabled && <span className="link small">edit</span>}</>
               : <span className="muted">{placeholder ?? "Choose…"}</span>}
      </button>
      <dialog ref={dialog} className="modal condition-modal" onClose={() => setEditing(false)} onClick={(e) => { if (e.target === dialog.current) dialog.current?.close(); }}>
        <div className="card-head">
          <h3>{mode === "series" ? "Choose a line" : "Build a condition"}</h3>
          <button className="small-btn" onClick={() => dialog.current?.close()}>Close</button>
        </div>
        {!typing && cat && (
          <div className="cond-builder">
            <div className="cond-step"><span className="step">1</span><strong>{mode === "series" ? "The line" : "When"}</strong>
              <SeriesPicker value={left} onChange={setLeft} cat={cat} allowPatterns={allowPatterns && mode !== "series"} /></div>
            {mode === "condition" && isPattern && (
              <p className="small">…<strong>confirms</strong> (the candle it completes on). Choose bottom/top above for buys or sells.</p>
            )}
            {mode === "condition" && !isPattern && (
              <>
                <div className="cond-step"><span className="step">2</span><strong>Does this</strong>
                  <div className="segmented wrap">{OPS.map((o) => (
                    <button key={o.op} className={op === o.op ? "active" : undefined} onClick={() => setOp(o.op)}>{o.label}</button>))}</div>
                </div>
                <div className="cond-step"><span className="step">3</span>
                  {op === "between" ? (
                    <div className="series-picker">
                      <input type="number" step="any" value={rightNum} onChange={(e) => setRightNum(e.target.value)}
                             className="num-input" aria-label="low bound" />
                      <span>and</span>
                      <input type="number" step="any" value={upperNum} onChange={(e) => setUpperNum(e.target.value)}
                             className="num-input" aria-label="high bound" />
                      <span className="muted small">both included; for lines as bounds (e.g. between the Bollinger bands), type it instead</span>
                    </div>
                  ) : TREND.has(op) ? (
                    <label>over <input type="number" min={1} max={50} value={bars} className="num-input"
                                       onChange={(e) => setBars(Math.max(1, Number(e.target.value)))} /> candle{bars > 1 ? "s" : ""}</label>
                  ) : (
                    <div>
                      <div className="segmented">
                        <button className={rightKind === "number" ? "active" : undefined} onClick={() => setRightKind("number")}>a number</button>
                        <button className={rightKind === "series" ? "active" : undefined} onClick={() => setRightKind("series")}>price or another indicator</button>
                      </div>
                      {rightKind === "number" ? (
                        <div className="series-picker">
                          <input type="number" step="any" value={rightNum} onChange={(e) => setRightNum(e.target.value)} className="num-input" />
                          {quick.map((q) => <button key={q} className="chip" onClick={() => setRightNum(String(q))}>{q}</button>)}
                        </div>
                      ) : <SeriesPicker value={right} onChange={setRight} cat={cat} allowPatterns={false} />}
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
        )}
        {typing && (
          <label>Condition text <input className="mono" value={value} autoFocus onChange={(e) => onChange(e.target.value)}
            placeholder="RSI(14) crosses_below 30" /></label>
        )}
        <div className="cond-preview">
          <code>{shown}</code>
          {check && (check.ok
            ? <p className="small good-text">✓ Understood{check.mirrored ? <> · for sells it becomes <code>{check.mirrored}</code></> : null}</p>
            : <p className="small banner">{check.error}</p>)}
        </div>
        <div className="modal-actions">
          <button className="link small" onClick={() => setTyping(!typing)}>{typing ? "Back to choosing" : "Type it instead"}</button>
          {!typing && <button className="primary" onClick={useIt}>Use this</button>}
          {typing && <button className="primary" onClick={() => dialog.current?.close()}>Done</button>}
        </div>
      </dialog>
    </span>
  );
}
