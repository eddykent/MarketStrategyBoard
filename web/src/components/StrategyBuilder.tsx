import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, type StrategyFile, type StrategyInfo } from "../api";
import { BacktestPanel, FinderPanel, useStopModes } from "./BacktestPanels";
import { StopModesPanel } from "./StopModesPanel";
import { ConditionField } from "./ConditionDialog";
import { ErrorBoundary } from "./ErrorBoundary";
import { Confirm } from "./Dialog";

type Exit = Record<string, number | string>;
const EXIT_KINDS: Record<string, string> = { atr: "ATR", pips: "pips", indicator: "indicator", rr: "x the stop" };
const TIMEFRAMES: [string, string][] = [
  ["same", "the signal's own timeframe"], ["next", "one timeframe up"], ["next2", "two timeframes up"],
  ["15m", "15 minutes"], ["1h", "1 hour"], ["4h", "4 hours"], ["D", "daily"], ["W", "weekly"],
];

function blank(name: string, id: string): StrategyFile {
  return {
    id, name, description: "", enabled: false, filters: [],
    triggers: [{ name: "Trigger", mirror_name: "Trigger (sell)", when: "RSI(14) crosses_below 30", side: "buy",
                 style: "reversal" }],
    exits: { stop: { atr: 1 }, target: { atr: 1 } },
  };
}

function slug(s: string) {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64) || "strategy";
}

/** Build, edit, enable, import and export your own strategies (built-ins: duplicate to edit). */
export function StrategyBuilder({ onChanged, features = [] }: { onChanged: () => void; features?: string[] }) {
  const stopModes = useStopModes();
  const [finding, setFinding] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [list, setList] = useState<StrategyInfo[]>([]);
  const [draft, setDraft] = useState<StrategyFile | null>(null);
  const [readOnly, setReadOnly] = useState(false);
  const [isNew, setIsNew] = useState(false);
  const [message, setMessage] = useState<{ text: string; bad: boolean } | null>(null);

  const reload = () => api.strategies().then((r) => setList(r.strategies)).catch((e: Error) => say(e.message, true));
  const say = (text: string, bad = false) => setMessage({ text, bad });

  // No closing on a click beside the dialog (Edward, 2026-11-25): only the Close button (or Esc) closes it.
  const [confirmDelete, setConfirmDelete] = useState(false);
  const hasBacktest = features.includes("backtest");

  const open = () => { setMessage(null); reload(); dialog.current?.showModal(); };

  const edit = (s: StrategyInfo) => {
    setMessage(null);
    api.strategy(s.id).then((f) => {
      setDraft({ ...f, filters: f.filters ?? [], exits: { stop: { atr: 1 }, target: { atr: 1 }, ...(f.exits ?? {}) } });
      setReadOnly(s.builtin); setIsNew(false);
    })
      .catch((e: Error) => say(e.message, true));
  };

  const create = () => {
    setFinding(false);
    api.strategyName().then(({ name, id }) => { setDraft(blank(name, id)); setReadOnly(false); setIsNew(true); setMessage(null); })
      .catch((e: Error) => say(e.message, true));
  };

  const duplicate = () => {
    if (!draft) return;
    api.strategyName().then(({ name, id }) => {
      setDraft({ ...draft, id, name, enabled: false, description: `Copy of ${draft.name}. ${draft.description ?? ""}`.trim() });
      setReadOnly(false); setIsNew(true); say("A copy: change it, then Save.");
    });
  };

  const save = (overwrite: boolean) => {
    if (!draft) return;
    api.saveStrategy({ strategy: draft, overwrite })
      .then((saved) => { setDraft(saved); setIsNew(false); say(`Saved "${saved.name}".`); reload(); onChanged(); })
      .catch((e: Error) => say(e.message, true));
  };

  const remove = () => {
    if (!draft) return;
    setConfirmDelete(false);
    api.deleteStrategy(draft.id).then(() => { setDraft(null); say("Deleted."); reload(); onChanged(); })
      .catch((e: Error) => say(e.message, true));
  };

  const importFile = (file: File) => {
    file.text().then((text) => {
      let data: StrategyFile;
      try { data = JSON.parse(text); } catch { say("That file isn't valid JSON.", true); return; }
      api.saveStrategy({ strategy: data })
        .then((s) => { say(`Imported "${s.name}" (switched ${s.enabled ? "on" : "off"}).`); reload(); onChanged(); setDraft(s); setIsNew(false); setReadOnly(false); })
        .catch((e: Error) => {
          if (/already exists/.test(e.message)) {
            api.saveStrategy({ strategy: data, keep_both: true })
              .then((s) => { say(`An id clash: imported as "${s.name}" (${s.id}) so both are kept.`); reload(); onChanged(); })
              .catch((e2: Error) => say(e2.message, true));
          } else say(e.message, true);
        });
    });
  };

  const set = (patch: Partial<StrategyFile>) => draft && setDraft({ ...draft, ...patch });
  const setTrigger = (i: number, patch: Record<string, unknown>) =>
    draft && setDraft({ ...draft, triggers: draft.triggers.map((t, j) => (j === i ? { ...t, ...patch } : t)) });
  const setFilter = (i: number, patch: Record<string, unknown>) =>
    draft && setDraft({ ...draft, filters: draft.filters.map((f, j) => (j === i ? { ...f, ...patch } : f)) });
  const setExit = (leg: "stop" | "target", kind: string, value: string) => {
    if (!draft) return;
    const v: Exit = { [kind]: kind === "indicator" ? value : Number(value) };
    setDraft({ ...draft, exits: { ...(draft.exits ?? {}), [leg]: v } });
  };

  const exitRow = (leg: "stop" | "target") => {
    const [kind, value] = Object.entries(draft!.exits?.[leg] ?? { atr: 1 })[0];
    return (
      <label key={leg}>
        {leg === "stop" ? "Stop" : "Target"}
        <span className="row">
          {kind === "indicator"
            ? <ConditionField mode="series" value={String(value)} disabled={readOnly} onChange={(t) => setExit(leg, kind, t)} />
            : <input type="number" step="any" min={0} value={String(value)} disabled={readOnly}
                     onChange={(e) => setExit(leg, kind, e.target.value)} />}
          <select value={kind} disabled={readOnly} onChange={(e) => setExit(leg, e.target.value, e.target.value === "indicator" ? "Bollinger(20,2).lower" : "1")}>
            {Object.entries(EXIT_KINDS).filter(([k]) => leg === "target" || k !== "rr").map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </span>
      </label>
    );
  };

  return (
    <>
      <button onClick={open}>Strategies</button>
      {createPortal(
      <dialog ref={dialog} className="modal wide-modal" aria-labelledby="builder-title">
        <div className="card-head">
          <h3 id="builder-title">Strategies</h3>
          <button className="small-btn" onClick={() => dialog.current?.close()}>Close</button>
        </div>
        <div className="builder">
          <div className="builder-list">
            <button className="primary small-btn" onClick={create}>+ New strategy</button>
            <button className="small-btn" onClick={() => fileInput.current?.click()} title="Load a strategy from a .json file">Import</button>
            {features.includes("finder") && (
              <button className="small-btn" onClick={() => { setFinding(true); setDraft(null); }}>Find strategies…</button>)}
            <input ref={fileInput} type="file" accept=".json,application/json" hidden
                   onChange={(e) => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = ""; }} />
            <ul>
              {list.map((s) => (
                <li key={s.id}>
                  <button className={draft?.id === s.id ? "active" : undefined} onClick={() => { setFinding(false); edit(s); }}>
                    {s.index ? <><span className="kept-no">#{s.index}</span>{" "}</> : null}{s.name}{" "}
                    <span className="muted small">{s.builtin ? "built-in" : s.enabled ? "· live" : "· off"}
                    {s.error ? " · broken file" : ""}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
          <div className="builder-form"><ErrorBoundary label="the strategy editor">
            {message && <p className={message.bad ? "banner" : "muted small"} role={message.bad ? "alert" : undefined}>{message.text}</p>}
            {finding && !draft && <FinderPanel onSaved={() => { reload(); onChanged(); }} />}
            {!draft && !finding && <p className="muted">Choose a strategy, or make a new one. A strategy is <strong>triggers</strong>{" "}
              (any of them makes a signal), <strong>filters</strong> (all must agree) and <strong>exits</strong> (where the stop and target go).
              Click any condition to change it.</p>}
            {draft && (
              <>
                {readOnly && <p className="muted small">Built-in strategies can't be changed. <button className="link" onClick={duplicate}>Duplicate to edit</button></p>}
                {!isNew && (draft.index || draft.created || draft.pairs || draft.timeframes) && (
                  <p className="muted small strategy-meta">
                    {draft.index ? <>Strategy <strong>#{draft.index}</strong></> : null}
                    {draft.created ? <> · created {new Date(draft.created).toLocaleString()}</> : null}
                    {draft.pairs?.length ? <> · runs on {draft.pairs.join(", ")}</> : null}
                    {draft.timeframes?.length ? <> · {draft.timeframes.join(", ")} only</> : null}
                    {draft.found?.on ? <> · found by the finder {new Date(draft.found.on).toLocaleDateString()}</> : null}
                  </p>)}
                <label>Name<input value={draft.name} disabled={readOnly}
                  onChange={(e) => set({ name: e.target.value, ...(isNew ? { id: slug(e.target.value) } : {}) })} /></label>
                <label>Id<input value={draft.id} disabled={readOnly || !isNew} onChange={(e) => set({ id: slug(e.target.value) })} /></label>
                <label>About<textarea className="about" rows={2} value={draft.description ?? ""} disabled={readOnly}
                  onChange={(e) => set({ description: e.target.value })} /></label>
                <label className="check"><input type="checkbox" checked={!!draft.enabled} disabled={readOnly}
                  onChange={(e) => set({ enabled: e.target.checked })} /> Run live (signals are logged and get a track record)</label>

                <h4>Triggers <span className="muted small">written for buys, mirrored for sells</span></h4>
                {draft.triggers.length > 1 && (
                  <div className="builder-row small trigger-logic">
                    <span className="row-label">Fire when</span>
                    <select value={draft.trigger_logic ?? "any"} disabled={readOnly}
                            onChange={(e) => set({ trigger_logic: e.target.value as "any" | "all" })}>
                      <option value="any">any one trigger fires (OR)</option>
                      <option value="all">all triggers fire together (AND)</option>
                    </select>
                    {draft.trigger_logic === "all" && (
                      <label title="How close together they must be: 0 = the same candle">within
                        <input type="number" min={0} max={50} className="num-input" disabled={readOnly}
                               value={draft.trigger_within ?? 3}
                               onChange={(e) => set({ trigger_within: Math.max(0, Math.min(50, Number(e.target.value) || 0)) })} />
                        candles</label>)}
                  </div>
                )}
                {draft.triggers.map((t, i) => (
                  <div key={i} className="builder-card">
                    <div className="builder-row">
                      <span className="row-label">{t.side === "sell" ? "Sell" : "Buy"} when</span>
                      <ConditionField value={String(t.when ?? "")} disabled={readOnly} placeholder="Choose what triggers it…"
                                      onChange={(when) => setTrigger(i, { when })} />
                      {!readOnly && draft.triggers.length > 1 &&
                        <button className="link" aria-label="Remove trigger" onClick={() => set({ triggers: draft.triggers.filter((_, j) => j !== i) })}>✕</button>}
                    </div>
                    <div className="builder-row small">
                      <label>Called <input placeholder="e.g. RSI oversold" value={String(t.name ?? "")} disabled={readOnly}
                                           onChange={(e) => setTrigger(i, { name: e.target.value })} /></label>
                      <label>and for {t.side === "sell" ? "buys" : "sells"} <input placeholder="e.g. RSI overbought" value={String(t.mirror_name ?? "")}
                                           disabled={readOnly} onChange={(e) => setTrigger(i, { mirror_name: e.target.value })} /></label>
                      <label>Written for
                        <select value={String(t.side ?? "buy")} disabled={readOnly} onChange={(e) => setTrigger(i, { side: e.target.value })}>
                          <option value="buy">buys (mirrored for sells)</option><option value="sell">sells (mirrored for buys)</option></select></label>
                      <label title="Reversal: expects price to turn. Momentum: expects it to carry on. Decides how the currency strength check reads it.">Type
                        <select value={String(t.style ?? "reversal")} disabled={readOnly} onChange={(e) => setTrigger(i, { style: e.target.value })}>
                          <option value="reversal">reversal (price should turn)</option><option value="momentum">momentum (price should carry on)</option></select></label>
                    </div>
                  </div>
                ))}
                {!readOnly && <button className="link small" onClick={() => set({ triggers: [...draft.triggers, { name: "", when: "", side: "buy", style: "momentum", mirror_name: "" }] })}>+ add a trigger</button>}

                <h4>Filters <span className="muted small">all must hold; other timeframes use closed candles only</span></h4>
                {draft.filters.length === 0 && <p className="muted small">No filters: every trigger becomes a signal (currency strength still judges it).</p>}
                {draft.filters.map((f, i) => (
                  <div key={i} className="builder-row builder-card">
                    <span className="row-label">Only if</span>
                    <ConditionField value={String(f.when ?? "")} disabled={readOnly} allowPatterns={false}
                                    placeholder="Choose a condition…" onChange={(when) => setFilter(i, { when })} />
                    <label className="small">on
                      <select value={String(f.timeframe ?? "same")} disabled={readOnly} onChange={(e) => setFilter(i, { timeframe: e.target.value })}>
                        {TIMEFRAMES.map(([t, l]) => <option key={t} value={t}>{l}</option>)}</select></label>
                    {!readOnly && <button className="link" aria-label="Remove filter" onClick={() => set({ filters: draft.filters.filter((_, j) => j !== i) })}>✕</button>}
                  </div>
                ))}
                {!readOnly && <button className="link small" onClick={() => set({ filters: [...draft.filters, { when: "", timeframe: "same" }] })}>+ add a filter</button>}

                <h4>Exits</h4>
                <div className="builder-exits">{exitRow("stop")}{exitRow("target")}</div>
                <div className="builder-card builder-exit-when">
                  <div className="exit-when-head">
                    <span className="row-label">Exit signal</span>
                    <span className="muted small">optional: close an open trade early when this happens (written for buys, mirrored for sells)</span>
                  </div>
                  <ConditionField value={String(draft.exits?.when ?? "")} disabled={readOnly}
                                  placeholder="e.g. RSI(14) crosses_above 70"
                                  onChange={(t) => set({ exits: { ...(draft.exits ?? {}), when: t || undefined } })} />
                </div>
                {hasBacktest && stopModes.length > 0 && (
                  <div className="builder-row small">
                    <span className="row-label" title="How the stop behaves in the rollover and news window. Only changes 15m and 1h trades.">Stop mode</span>
                    <select value={draft.exits?.stop_mode ?? "broker"} disabled={readOnly}
                            onChange={(e) => set({ exits: { ...(draft.exits ?? {}), stop_mode: e.target.value === "broker" ? undefined : e.target.value } })}>
                      {stopModes.map((m) => <option key={m.mode} value={m.mode}>{m.label}</option>)}</select>
                    <span className="muted small">how the stop behaves around the rollover and news releases (15m and 1h)</span>
                  </div>
                )}

                <div className="modal-actions">
                  <a className="small-btn" href={`/api/strategies/${draft.id}?download=true`} download title="Save this strategy as a .json file">Export</a>
                  {!readOnly && !isNew && <button className="small-btn danger" onClick={() => setConfirmDelete(true)}>Delete</button>}
                  {!readOnly && <button className="primary" onClick={() => save(!isNew)}>Save</button>}
                </div>
                <Confirm open={confirmDelete} title="Delete this strategy?" confirm="Delete" onConfirm={remove}
                         onCancel={() => setConfirmDelete(false)}
                         message={<p>"{draft.name}" will be deleted. Its logged signals stay in the history. This can't be undone
                           (export it first if you might want it back).</p>} />
                {hasBacktest && !isNew && <BacktestPanel key={draft.id} strategyId={draft.id} onSaved={() => { reload(); onChanged(); }} />}
                {hasBacktest && !isNew && <StopModesPanel key={"stops-" + draft.id} strategyId={draft.id} />}
                {!hasBacktest && !isNew && (
                  <div className="locked-panel" aria-disabled="true">
                    <p><span aria-hidden="true">🔒</span> <strong>Backtest</strong> and the <strong>stop modes check</strong> come with the
                      MarketStrategyBoard Backtest add-on.</p>
                    <div className="locked-ghost"><span>Trades</span><span>Won</span><span>Per trade</span><span>Max drawdown</span></div>
                  </div>
                )}
              </>
            )}
          </ErrorBoundary></div>
        </div>
      </dialog>, document.body)}
    </>
  );
}
