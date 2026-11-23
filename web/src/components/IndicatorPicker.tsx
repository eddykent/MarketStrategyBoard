import { useEffect, useMemo, useRef, useState } from "react";
import { api, type IndicatorInfo } from "../api";

const ALL = "__all__";

/** The reference text the engine understands, e.g. "Bollinger(20,2).upper" or "RSI(14)". */
export function refText(ind: IndicatorInfo, params: Record<string, number>, output: string): string {
  const args = Object.keys(ind.params).map((k) => String(Number(params[k] ?? ind.params[k]))).join(",");
  return `${ind.name}(${args})` + (ind.outputs.length > 1 ? `.${output}` : "");
}

interface Props {
  refs: string[];
  onChange: (refs: string[]) => void;
  defaults: string[];
  only: "indicators" | "patterns";     // which part of the registry this picker offers
}

/** Indicators as removable badges, plus a dialog to add more from the registry. */
export function IndicatorPicker({ refs, onChange, defaults, only }: Props) {
  const noun = only === "patterns" ? "pattern" : "indicator";
  const dialog = useRef<HTMLDialogElement>(null);
  const [catalogue, setCatalogue] = useState<IndicatorInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [params, setParams] = useState<Record<string, number>>({});
  const [output, setOutput] = useState(ALL);

  const chosen = useMemo(() => catalogue?.find((i) => i.name === name) ?? null, [catalogue, name]);

  const choose = (ind: IndicatorInfo) => {
    setName(ind.name);
    setParams({ ...ind.params });
    setOutput(ind.outputs.length > 1 && !ind.pattern ? ALL : ind.outputs[0]);
  };

  const open = () => {
    dialog.current?.showModal();
    if (!catalogue) {
      api.indicators()
        .then((r) => {
          const list = r.indicators.filter((i) => i.pattern === (only === "patterns"));
          setCatalogue(list);
          if (list.length) choose(list[0]);
        })
        .catch((e: Error) => setError(e.message));
    }
  };

  const toAdd = chosen
    ? (output === ALL ? chosen.outputs : [output]).map((o) => refText(chosen, params, o))
    : [];

  const add = () => {
    const next = [...refs];
    for (const r of toAdd) if (!next.includes(r)) next.push(r);
    onChange(next);
    dialog.current?.close();
  };

  // Close when clicking the dark backdrop around the dialog.
  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    const onClick = (e: MouseEvent) => { if (e.target === d) d.close(); };
    d.addEventListener("click", onClick);
    return () => d.removeEventListener("click", onClick);
  }, []);

  const paramsValid = chosen ? Object.values(params).every((v) => Number.isFinite(v) && v > 0) : false;

  return (
    <div className="indicator-badges">
      <span className="muted small group-label">{only === "patterns" ? "Patterns" : "Indicators"}</span>
      {refs.length === 0 && <span className="muted small">none</span>}
      {refs.map((r) => (
        <span key={r} className="badge">
          <code>{r}</code>
          <button aria-label={`Remove ${r}`} title="Remove" onClick={() => onChange(refs.filter((x) => x !== r))}>✕</button>
        </span>
      ))}
      <button className="badge add" onClick={open}>+ Add {noun}</button>
      {refs.join() !== defaults.join() && (
        <button className="link small" onClick={() => onChange(defaults)}>Reset</button>
      )}

      <dialog ref={dialog} className="modal" aria-labelledby={`picker-title-${only}`}>
        <form method="dialog" onSubmit={(e) => { e.preventDefault(); if (paramsValid) add(); }}>
          <h3 id={`picker-title-${only}`}>Add {only === "patterns" ? "a pattern" : "an indicator"}</h3>
          {error && <p className="banner" role="alert">{error}</p>}
          {!catalogue && !error && <p className="muted small">Loading…</p>}
          {catalogue && (
            <div className="picker">
              <ul className="picker-list" role="listbox" aria-label={only === "patterns" ? "Patterns" : "Indicators"}>
                {catalogue.map((i) => (
                  <li key={i.name}>
                    <button type="button" role="option" aria-selected={i.name === name}
                            className={i.name === name ? "active" : undefined} onClick={() => choose(i)}>
                      {i.name.replace(/([a-z])([A-Z])/g, "$1 $2")}
                    </button>
                  </li>
                ))}
              </ul>
              {chosen && (
                <div className="picker-form">
                  <p className="small">{chosen.description}</p>
                  {Object.keys(chosen.params).map((k) => (
                    <label key={k}>
                      {k}
                      <input type="number" step="any" min="0" value={params[k] ?? ""}
                             onChange={(e) => setParams({ ...params, [k]: Number(e.target.value) })} />
                    </label>
                  ))}
                  {chosen.outputs.length > 1 && !chosen.pattern && (
                    <label>
                      Output
                      <select value={output} onChange={(e) => setOutput(e.target.value)}>
                        <option value={ALL}>all ({chosen.outputs.join(", ")})</option>
                        {chosen.outputs.map((o) => <option key={o} value={o}>{o}</option>)}
                      </select>
                    </label>
                  )}
                  {chosen.pattern && (
                    <p className="muted small">Patterns are drawn as shapes on the candles (both directions).</p>
                  )}
                  <p className="small">Adds: {toAdd.map((r) => <code key={r}>{r} </code>)}</p>
                </div>
              )}
            </div>
          )}
          <div className="modal-actions">
            <button type="button" className="link" onClick={() => dialog.current?.close()}>Cancel</button>
            <button type="submit" className="primary" disabled={!paramsValid}>Add</button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
