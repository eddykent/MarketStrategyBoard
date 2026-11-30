import { useState } from "react";
import type { Signal, TradePlan } from "../api";
import { signed, when } from "../format";
import { VERDICT_WHY, filterLabel, filterValue, filtersOf } from "../signalInfo";
import { SignalChart } from "./SignalChart";
import { TrackRecord } from "./TrackRecord";
import { label, unit } from "../instruments";

interface Props {
  signal: Signal;
  timeframes: string[];
  method: string;
  onClose: () => void;
}

function money(v: number | null, ccy: string): string {
  if (v == null) return "–";
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency: ccy, maximumFractionDigits: 2 }).format(v);
  } catch {
    return `${v.toFixed(2)} ${ccy}`;
  }
}

const price = (v: number) => String(+v.toPrecision(6));

// Plain-English names and hints for pattern quality metrics (sizes are in ATR, so they compare across
// pairs and timeframes).
const METRIC_INFO: Record<string, [string, string]> = {
  height_atr: ["Height", "from the peaks to the neckline"],
  mismatch_atr: ["Peaks apart", "0 = perfectly level"],
  shoulder_mismatch_atr: ["Shoulders apart", "0 = perfectly level"],
  head_above_atr: ["Head above shoulders", ""],
  neckline_slope_atr: ["Neckline slope", "rise over the pattern; 0 = flat"],
  width: ["Width", "candles from first to last swing"],
  balance: ["Balance", "left half / right half; 1 = symmetrical"],
  break_atr: ["Break size", "how far past the line the confirming candle closed"],
  upper_slope_atr: ["Upper line slope", "rise over the pattern"],
  lower_slope_atr: ["Lower line slope", "rise over the pattern"],
  narrowing_atr: ["Narrowing", "how much the lines close in; negative = widening"],
  fit_atr: ["Fit", "worst miss of a swing from its line; smaller = cleaner"],
  xa_atr: ["XA leg", "size of the first leg"],
  ab_ratio: ["AB / XA", ""], bc_ratio: ["BC / AB", ""], cd_ratio: ["CD / BC", ""], ad_ratio: ["AD / XA", ""],
  xc_ratio: ["XC / XA", ""], cd_xc_ratio: ["CD / XC", ""],
};

const MORE_INFO: Record<string, [string, string]> = {
  spacing_unevenness: ["Spacing", "how unevenly the swings are spaced in time; 0 = even"],
  ratio_error: ["Ratio error", "average distance from the textbook ratios, in tolerances; 0 = perfect"],
  smallest_swing_atr: ["Smallest swing", "the least prominent swing; bigger = clearer"],
  closes_through_lines: ["Early closes through lines", "closes beyond the lines inside the pattern; 0 = clean"],
  prior_move_atr: ["Move into it", "over as many candles as the pattern is wide"],
  prior_trend: ["Prior trend", "reversal patterns need a trend to reverse"],
  target: ["Target", "the pattern's own projection"],
  target_atr: ["Target distance", "from the confirming close"],
  stop_beyond_pattern: ["Stop beyond pattern", "where the pattern would be wrong"],
  reward_risk: ["Reward : risk", "pattern target vs that stop"],
  candle_atr: ["Breakout candle", "its size vs ATR"],
  apex_fraction: ["Towards the apex", "how far to where the lines meet; breaking near 1 is weaker"],
};

const GROUPS: [string, string, string][] = [
  ["accuracy", "Accuracy", "how close it is to the ideal pattern"],
  ["clarity", "Clarity", "how clearly it stands out from noise"],
  ["context", "Context", "whether the surroundings suit it"],
  ["projection", "Projection", "where it points, and the risk"],
  ["breakout", "Breakout", "how decisively it confirmed"],
  ["shape", "Shape", "its size and the slope of its lines"],
];

function show(k: string, v: number | string | null): string {
  if (v == null) return "–";
  if (typeof v !== "number") return v;
  if (k === "target" || k === "stop_beyond_pattern") return price(v);
  if (k === "reward_risk") return `${+v.toFixed(2)} : 1`;
  if (k === "apex_fraction" || k === "spacing_unevenness") return `${Math.round(v * 100)}%`;
  return `${+v.toFixed(2)}${k.endsWith("_atr") ? " ATR" : ""}`;
}

/** The pattern behind a pattern signal: its quality, grouped as in the design, in plain words. */
function PatternMetrics({ signal }: { signal: Signal }) {
  const pat = signal.components.find((c) => c.kind === "trigger" && c.pattern)?.pattern;
  if (!pat) return null;
  const quality = pat.quality ?? { accuracy: pat.metrics };
  return (
    <div className="pattern-metrics">
      <p className="small"><strong>{pat.name}</strong> quality. The bar is its <strong>percentile</strong>
        {pat.percentile_of ? <> among every {pat.percentile_of}</> : null}: 50% is typical, 90% is bigger than 9 in 10.</p>
      {GROUPS.filter(([g]) => quality[g] && Object.keys(quality[g]).length).map(([g, title, hint]) => (
        <details key={g} open={g !== "shape"}>
          <summary><strong>{title}</strong> <span className="muted small">· {hint}</span></summary>
          <table className="plan">
            <tbody>
              {Object.entries(quality[g]).filter(([k]) => k !== "class").map(([k, v]) => {
                const [label, tip] = MORE_INFO[k] ?? METRIC_INFO[k] ?? [k.replace(/_/g, " "), ""];
                return (
                  <tr key={k}>
                    <th scope="row">{label}</th>
                    <td className="mono">{show(k, v)}</td>
                    <td className="pct-cell">{pat.percentiles?.[k] != null && (
                      <span className="pct" title={`Higher than ${pat.percentiles[k]}% of them`}>
                        <span className="pct-bar" style={{ width: `${pat.percentiles[k]}%` }} />
                        <span className="pct-num">{Math.round(pat.percentiles[k])}%</span>
                      </span>)}</td>
                    <td className="muted small">{tip}</td>
                  </tr>
                );
              })}
              {g === "context" && (
                <tr><th scope="row">Strength verdict</th><td>{signal.verdict}</td>
                    <td className="muted small">on {signal.timeframe}</td></tr>
              )}
            </tbody>
          </table>
        </details>
      ))}
    </div>
  );
}

/** Levels, pips, reward:risk and position size for one signal. */
function Plan({ plan: p, side, pair }: { plan: TradePlan; side: "BUY" | "SELL"; pair: string }) {
  return (
    <>
      <table className="plan">
        <tbody>
          <tr><th scope="row">{side === "BUY" ? "Buy" : "Sell"} at</th><td className="mono">{price(p.entry)}</td><td /></tr>
          <tr><th scope="row">Stop</th><td className="mono">{price(p.stop)}</td>
              <td className="muted">{p.stop_pips} {unit(pair)}</td></tr>
          <tr><th scope="row">Target</th><td className="mono">{price(p.target)}</td>
              <td className="muted">{p.target_pips} {unit(pair)}</td></tr>
          <tr><th scope="row">Reward : risk</th><td>{p.reward_risk == null ? "–" : `${p.reward_risk} : 1`}</td><td /></tr>
          <tr><th scope="row">Size</th><td><strong>{p.lots == null ? "–" : `${p.lots} lots`}</strong></td>
              <td className="muted">{p.lots == null ? "" : `${Math.round(p.lots * 100000).toLocaleString()} units`}</td></tr>
          <tr><th scope="row">At risk</th><td>{money(p.risk_money, p.account_currency)}</td>
              <td className="muted">{p.risk_percent}% of {money(p.balance, p.account_currency)}</td></tr>
          <tr><th scope="row">If target</th><td>{money(p.reward_money, p.account_currency)}</td><td /></tr>
        </tbody>
      </table>
      {p.warning && <p className="banner small" role="note">{p.warning}</p>}
    </>
  );
}

/** The chosen signal: its chart first, then a compact summary (what happened, filters, plan), then tabs for
 *  the longer parts (track record, pattern quality). */
export function SignalDetail({ signal: s, timeframes, method, onClose }: Props) {
  const filters = filtersOf(s);
  const isPattern = s.components.some((c) => c.kind === "trigger" && c.pattern);
  const [tab, setTab] = useState<"track" | "quality">("track");
  return (
    <section className="card wide signal-detail" aria-label="Selected signal">
      <div className="card-head">
        <h2>
          <span className={`side ${s.side.toLowerCase()}`}>{s.side}</span> {label(s.pair)}{" "}
          {s.timeframe} · {s.signal}
        </h2>
        <button className="link" onClick={onClose} aria-label="Close the selected signal">Close ✕</button>
      </div>
      <SignalChart signal={s} timeframes={timeframes} method={method} />
      <div className="why compact">
        <div>
          <h3>What happened</h3>
          <p>{s.detail} on the {s.timeframe} candle that closed {when(s.close_time)}.</p>
          <p className="muted small">
            {s.style === "momentum" ? "Momentum: expects the move to continue." : "Reversal: expects price to turn."}{" "}
            Strategy <strong>{s.strategy}</strong> · score {signed(s.score, 0)} · 1 ATR ≈ {s.atr_pips?.toFixed(1) ?? "–"} {unit(s.pair)}
          </p>
        </div>
        <div>
          <h3>Filters <span className="muted small">{VERDICT_WHY[s.verdict]}</span></h3>
          {filters.length === 0 ? (
            <p className="muted">This strategy has no filters.</p>
          ) : (
            <ul className="filters-list">
              {filters.map((c, i) => (
                <li key={i} className={c.passed ? "pass" : "fail"}>
                  <span className="mark" aria-label={c.passed ? "passed" : "blocked"}>{c.passed ? "✓" : "✗"}</span>
                  <span>{filterLabel(c, s.pair)} <span className="muted">[{c.timeframe}]</span>
                    {c.counts === false && <span className="muted small" title={c.note}> (shown, not counted)</span>}
                    {c.ignored && <span className="muted small" title="Market Mood Board wasn't running or had no news then, so this filter was ignored"> (ignored: {c.ignored})</span>}</span>
                  <span className="muted mono">{filterValue(c)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <h3>Plan</h3>
          {s.plan ? <Plan plan={s.plan} side={s.side} pair={s.pair} /> : <p className="muted">No plan for this signal.</p>}
        </div>
      </div>
      <div className="tabs" role="tablist" aria-label="More about this signal">
        <button role="tab" aria-selected={tab === "track"} onClick={() => setTab("track")}>Track record</button>
        {isPattern && <button role="tab" aria-selected={tab === "quality"} onClick={() => setTab("quality")}>Pattern quality</button>}
      </div>
      <div className="tab-panel" role="tabpanel">
        {tab === "quality" && isPattern ? <PatternMetrics signal={s} /> : <TrackRecord signal={s} />}
      </div>
    </section>
  );
}
