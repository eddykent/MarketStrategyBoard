import { useEffect, useState } from "react";
import { ConditionField } from "./ConditionDialog";

// Kept #94 (Edward, 2026-11-28): your own selection of triggers, filters and exit signals for the finder, each with
// its own settings, the same indicator as many times as you like. Kept in this browser between visits.

export interface TriggerRow { name?: string; when: string }
export interface FilterRow { when: string; timeframe: string }
export interface ExitRow { name?: string; when: string }
export interface Selection { triggers: TriggerRow[]; filters: FilterRow[]; exits: ExitRow[] }
type Kind = keyof Selection;
interface Sets {
  triggers: Record<string, TriggerRow[]>; filters: Record<string, FilterRow[]>; exits: Record<string, ExitRow[]>;
  timeframes: string[]; max: number;
}

const KEY = "fsb.finder.selection";
const EMPTY: Selection = { triggers: [], filters: [], exits: [] };
const LABEL: Record<Kind, string> = { triggers: "Triggers", filters: "Filters", exits: "Exit signals" };
const SET_LABEL: Record<string, string> = {
  standard: "the standard list", all: "every indicator", heavy: "every indicator + patterns", triggers: "triggers reversed",
};

export function loadSelection(): Selection {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (s && Array.isArray(s.triggers) && Array.isArray(s.filters) && Array.isArray(s.exits)) return s;
  } catch { /* a broken save: start empty */ }
  return EMPTY;
}

export function SelectionEditor({ value, onChange, show }: {
  value: Selection; onChange: (s: Selection) => void; show: Kind[];
}) {
  const [tab, setTab] = useState<Kind>(show[0] ?? "triggers");
  const [sets, setSets] = useState<Sets | null>(null);
  useEffect(() => {
    fetch("/api/plugins/backtest/finder/sets").then((r) => r.json()).then(setSets).catch(() => setSets(null));
  }, []);
  useEffect(() => { if (!show.includes(tab) && show.length) setTab(show[0]); }, [show, tab]);
  useEffect(() => { localStorage.setItem(KEY, JSON.stringify(value)); }, [value]);

  const rows = value[tab] as (TriggerRow | FilterRow | ExitRow)[];
  const put = (list: (TriggerRow | FilterRow | ExitRow)[]) => onChange({ ...value, [tab]: list });
  const setRow = (i: number, patch: Partial<FilterRow & TriggerRow>) => put(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const add = () => put([...rows, tab === "filters" ? { when: "", timeframe: "same" } : { when: "" }]);
  const copyFrom = (set: string) => {
    const src = (sets?.[tab] as Record<string, (TriggerRow | FilterRow | ExitRow)[]> | undefined)?.[set] ?? [];
    const have = new Set(rows.map((r) => r.when + ("timeframe" in r ? `|${r.timeframe}` : "")));
    put([...rows, ...src.filter((r) => !have.has(r.when + ("timeframe" in r ? `|${r.timeframe}` : "")))]);
  };
  const filled = rows.filter((r) => r.when.trim()).length;
  const max = sets?.max ?? 200;

  return (
    <div className="selection-editor">
      <div className="row-between">
        <div className="segmented" role="tablist" aria-label="Your selection">
          {show.map((k) => (
            <button key={k} role="tab" aria-selected={tab === k} aria-pressed={tab === k} onClick={() => setTab(k)}>
              {LABEL[k]} ({value[k].filter((r) => r.when.trim()).length})</button>))}
        </div>
        <span className="small">
          {sets && Object.keys(sets[tab]).map((s) => (
            <button key={s} className="link small" onClick={() => copyFrom(s)} title={`Add every line of ${SET_LABEL[s] ?? s} that isn't here yet`}>
              + {SET_LABEL[s] ?? s} ({(sets[tab] as Record<string, unknown[]>)[s].length})</button>))}
          {rows.length > 0 && <button className="link small" onClick={() => put([])}>clear</button>}
        </span>
      </div>
      {rows.length === 0 && <p className="muted small">Nothing yet. Add a line, or start from a copy of a built-in list above
        (then remove or change what you don't want). The same indicator can go in more than once with other settings.</p>}
      <ol className="selection-rows">
        {rows.map((r, i) => (
          <li key={i}>
            <ConditionField value={r.when} onChange={(when) => setRow(i, { when })}
                            placeholder={tab === "filters" ? "Choose a filter…" : tab === "exits" ? "Choose when to get out…" : "Choose a trigger…"} />
            {tab === "filters" && (
              <select value={(r as FilterRow).timeframe} onChange={(e) => setRow(i, { timeframe: e.target.value })}
                      title="Which timeframe the filter is checked on: the signal's own, one or two up, or a fixed one">
                {(sets?.timeframes ?? ["same", "next", "next2", "D"]).map((t) => <option key={t} value={t}>{t}</option>)}
              </select>)}
            <button className="link small" onClick={() => put(rows.filter((_, j) => j !== i))} aria-label="Remove this line">remove</button>
          </li>))}
      </ol>
      <p className="small">
        <button className="small-btn" onClick={add} disabled={rows.length >= max}>Add a line</button>{" "}
        <span className="muted">{filled} in use{rows.length > filled ? `, ${rows.length - filled} empty (ignored)` : ""}
          {tab === "triggers" ? ". Written for buys, mirrored for sells; one that buys on a fall is treated as a reversal." : ""}
          {tab === "exits" ? ". When to get out of a buy (mirrored for sells)." : ""}</span>
      </p>
    </div>
  );
}

/** The request fields for the parts using your own selection (empty lines left out). */
export function selectionBody(sel: Selection, use: { triggers: boolean; filters: boolean; exits: boolean }) {
  const ok = <T extends { when: string }>(l: T[]) => l.filter((r) => r.when.trim());
  return {
    ...(use.triggers ? { custom_triggers: ok(sel.triggers) } : {}),
    ...(use.filters ? { custom_filters: ok(sel.filters) } : {}),
    ...(use.exits ? { custom_exits: ok(sel.exits) } : {}),
  };
}
