import type { Signal, TradePlan } from "../api";
import { signed, when } from "../format";
import { VERDICT_WHY, filterLabel, filterValue, filtersOf } from "../signalInfo";
import { SignalChart } from "./SignalChart";
import { TrackRecord } from "./TrackRecord";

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

/** The pattern behind a pattern signal: its quality metrics in plain words. */
function PatternMetrics({ signal }: { signal: Signal }) {
  const pat = signal.components.find((c) => c.kind === "trigger" && c.pattern)?.pattern;
  if (!pat) return null;
  const rows = Object.entries(pat.metrics).filter(([k]) => k !== "class");
  return (
    <div className="pattern-metrics">
      <p className="small"><strong>{pat.name}</strong> quality (sizes in ATR, so they compare across pairs):</p>
      <table className="plan">
        <tbody>
          {rows.map(([k, v]) => {
            const [label, hint] = METRIC_INFO[k] ?? [k.replace(/_/g, " "), ""];
            const unit = k.endsWith("_atr") ? " ATR" : "";
            return (
              <tr key={k} title={hint || undefined}>
                <th scope="row">{label}</th>
                <td className="mono">{typeof v === "number" ? `${+v.toFixed(2)}${unit}` : v}</td>
                <td className="muted small">{hint}</td>
              </tr>
            );
          })}
          {pat.target != null && (
            <tr><th scope="row">Pattern target</th><td className="mono">{price(pat.target)}</td>
                <td className="muted small">the classic measured move</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

/** Levels, pips, reward:risk and position size for one signal. */
function Plan({ plan: p, side }: { plan: TradePlan; side: "BUY" | "SELL" }) {
  return (
    <>
      <table className="plan">
        <tbody>
          <tr><th scope="row">{side === "BUY" ? "Buy" : "Sell"} at</th><td className="mono">{price(p.entry)}</td><td /></tr>
          <tr><th scope="row">Stop</th><td className="mono">{price(p.stop)}</td>
              <td className="muted">{p.stop_pips} pips</td></tr>
          <tr><th scope="row">Target</th><td className="mono">{price(p.target)}</td>
              <td className="muted">{p.target_pips} pips</td></tr>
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

/** The chosen signal, full width: what happened, its filters, sizing, track record and chart. */
export function SignalDetail({ signal: s, timeframes, method, onClose }: Props) {
  const filters = filtersOf(s);
  return (
    <section className="card wide signal-detail" aria-label="Selected signal">
      <div className="card-head">
        <h2>
          <span className={`side ${s.side.toLowerCase()}`}>{s.side}</span> {s.pair.slice(0, 3)}/{s.pair.slice(3)}{" "}
          {s.timeframe} · {s.signal}
        </h2>
        <button className="link" onClick={onClose} aria-label="Close the selected signal">Close ✕</button>
      </div>
      <div className="why">
        <div>
          <h3>What happened</h3>
          <p>{s.detail} on the {s.timeframe} candle that closed {when(s.close_time)}.</p>
          <p className="muted">
            {s.style === "momentum" ? "Momentum signal: expects the move to continue."
                                    : "Reversal signal: expects price to turn."}{" "}
            Strategy: <strong>{s.strategy}</strong>.
          </p>
          <PatternMetrics signal={s} />
        </div>
        <div>
          <h3>Filters</h3>
          {filters.length === 0 ? (
            <p className="muted">This strategy has no filters.</p>
          ) : (
            <ul className="filters-list">
              {filters.map((c, i) => (
                <li key={i} className={c.passed ? "pass" : "fail"}>
                  <span className="mark" aria-label={c.passed ? "passed" : "blocked"}>{c.passed ? "✓" : "✗"}</span>
                  <span>{filterLabel(c, s.pair)} <span className="muted">[{c.timeframe}]</span></span>
                  <span className="muted mono">{filterValue(c)}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="muted">Verdict: {VERDICT_WHY[s.verdict]}</p>
        </div>
        <div>
          <h3>Size it up</h3>
          {s.plan ? <Plan plan={s.plan} side={s.side} /> : (
            <p>Close {s.close ?? "–"}. One ATR is about <strong>{s.atr_pips?.toFixed(1) ?? "–"} pips</strong>.</p>
          )}
          <p className="muted small">
            One ATR on {s.timeframe} is about {s.atr_pips?.toFixed(1) ?? "–"} pips. Score {signed(s.score, 1)}.
          </p>
        </div>
        <TrackRecord signal={s} />
      </div>
      <SignalChart signal={s} timeframes={timeframes} method={method} />
    </section>
  );
}
