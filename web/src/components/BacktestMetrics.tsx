import { useEffect, useRef } from "react";

// Display only: the numbers come from the paid backtest add-on.

type Group = Record<string, number | string | null>;
export interface Metrics { [group: string]: Group }
export interface OverTime {
  equity: { time: string[]; r: number[]; drawdown_r: number[] };
  monthly: { month: string; r: number; trades: number; win_rate: number }[];
  rolling: { trades: number; time: string[]; win_rate: number[]; expectancy_r: number[] };
}

const GROUPS: Record<string, string> = {
  returns: "Returns", risk: "Risk", risk_adjusted: "Risk-adjusted", trades: "Trades",
  is_it_real: "Is it real?", vs_benchmark: "Against buy and hold",
};

// label, unit, and what it means (shown on hover)
const INFO: Record<string, [string, string, string]> = {
  cagr_pct: ["Growth a year (CAGR)", "%", "Compound yearly growth of the money curve at your risk setting."],
  annual_r: ["R a year", "R", "Total R divided by the years tested."],
  best_month_r: ["Best month", "R", ""], worst_month_r: ["Worst month", "R", ""],
  profitable_months_pct: ["Months in profit", "%", "Share of calendar months that ended up."],
  best_year_r: ["Best year", "R", ""], worst_year_r: ["Worst year", "R", ""],
  volatility_pct: ["Volatility a year", "%", "How much the daily balance swings, scaled to a year."],
  max_drawdown_pct: ["Max drawdown", "%", "Biggest fall from a high, in money."],
  max_drawdown_r: ["Max drawdown", "R", "Biggest fall from a high, in R."],
  time_in_drawdown_pct: ["Time under water", "%", "Share of the time spent below a previous high."],
  longest_drawdown_days: ["Longest under water", " days", "Longest wait to get back to a previous high."],
  ulcer_index: ["Ulcer index", "", "Depth and length of drawdowns together (lower is calmer)."],
  sharpe: ["Sharpe (yearly)", "", "Average daily return over its swings, scaled to a year. Above 1 is good, above 2 rare."],
  sortino: ["Sortino", "", "Like Sharpe but only counts the downside swings."],
  calmar: ["Calmar", "", "Yearly growth divided by the max drawdown."],
  recovery_factor: ["Recovery factor", "", "Total R divided by the max drawdown in R."],
  sqn: ["SQN", "", "Van Tharp's system quality: (average R / spread of R) x sqrt(trades, max 100). Above 2 decent, above 3 good."],
  per_month: ["Trades a month", "", ""], avg_hold_hours: ["Average hold", " h", ""],
  avg_win_r: ["Average win", "R", ""], avg_loss_r: ["Average loss", "R", ""],
  payoff_ratio: ["Payoff ratio", "", "Average win divided by average loss."],
  largest_win_r: ["Largest win", "R", ""], largest_loss_r: ["Largest loss", "R", "Gaps and the spread can make it worse than -1R."],
  longest_winning_streak: ["Longest winning run", "", ""], longest_losing_streak: ["Longest losing run", "", ""],
  kelly_pct: ["Kelly", "%", "The 'optimal' risk per trade from win rate and payoff. Real traders use a quarter of it or less; negative means don't trade it."],
  t_stat: ["t-statistic", "", "How many standard errors the average R is from zero. Under 2: could easily be luck."],
  p_value: ["p-value", "", "Chance of an average this good with no real edge (one test; trying many strategies makes luck likelier)."],
  skew: ["Skew", "", "Positive: occasional big wins. Negative: occasional big losses."],
  kurtosis: ["Kurtosis", "", "How fat the tails are (0 = normal)."],
  tail_ratio: ["Tail ratio", "", "Size of the top 5% of trades over the bottom 5%. Above 1: wins run further than losses."],
  alpha_pct: ["Alpha a year", "%", "Return not explained by just holding the traded pairs."],
  beta: ["Beta", "", "How much it moves with holding the traded pairs (0 = unrelated)."],
  correlation: ["Correlation", "", "Daily correlation with holding the traded pairs."],
};

function fmt(key: string, v: number | string | null): string {
  if (v == null) return "–";
  if (typeof v === "string") return v;
  const unit = INFO[key]?.[1] ?? "";
  const sign = unit === "R" && v > 0 ? "+" : "";
  return `${sign}${v.toLocaleString(undefined, { maximumFractionDigits: 2 })}${unit}`;
}

/** Red for numbers that look bad, amber for worth-a-second-look (Edward, 2026-11-25). */
function metricTone(key: string, v: number | string | null): string {
  if (typeof v !== "number" || !Number.isFinite(v)) return "";
  const neg = ["cagr_pct", "annual_r", "worst_month_r", "worst_year_r", "sharpe", "sortino", "calmar", "recovery_factor",
               "sqn", "kelly_pct", "alpha_pct", "avg_win_r"];
  if (neg.includes(key) && v < 0) return "bad-text";
  if (key === "sharpe" && v < 1) return "meh-text";
  if (key === "sqn" && v < 2) return "meh-text";
  if (key === "profitable_months_pct" && v < 50) return "bad-text";
  if (key === "t_stat") return v < 0 ? "bad-text" : v < 2 ? "meh-text" : "";
  if (key === "p_value") return v > 0.05 ? "meh-text" : "";
  if (key === "max_drawdown_pct") return v > 30 ? "bad-text" : v > 15 ? "meh-text" : "";
  if (key === "time_in_drawdown_pct" && v > 80) return "meh-text";
  if (key === "largest_loss_r" && v < -2) return "bad-text";
  return "";
}

export function MetricGroups({ metrics }: { metrics: Metrics }) {
  const warning = (metrics as unknown as { warning?: string | null }).warning;
  return (
    <>
    {warning && <p className="banner small">{warning}</p>}
    <div className="metric-groups">
      {Object.entries(GROUPS).map(([g, title]) => metrics[g] && (
        <table key={g} className="track-record small">
          <thead><tr><th colSpan={2}>{title}</th></tr></thead>
          <tbody>
            {Object.entries(metrics[g]).filter(([k]) => k !== "benchmark").map(([k, v]) => (
              <tr key={k} title={INFO[k]?.[2] || undefined}>
                <th scope="row">{INFO[k]?.[0] ?? k}</th><td className={`num ${metricTone(k, v)}`}>{fmt(k, v)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </div>
    </>
  );
}

/** Winning and losing over time: equity with drawdown, R per month, and the rolling edge. */
export function OverTimeCharts({ data }: { data: OverTime }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!el.current) return;
    const node = el.current;
    import("plotly.js-finance-dist-min").then(({ default: Plotly }) => {
      const cs = getComputedStyle(document.documentElement);
      const c = (n: string) => cs.getPropertyValue(n).trim();
      const months = data.monthly.map((m) => m.month + "-15");
      // Win rate (Edward, 2026-11-25: "hard to read"): the rolling rate smoothed (a centred average over 15 points),
      // with the raw line faint behind it, against 50% and the whole backtest's own rate
      const raw = data.rolling.win_rate.map((w) => w * 100);
      const half = 7;
      const smooth = raw.map((_, i) => {
        const a = raw.slice(Math.max(0, i - half), i + half + 1);
        return a.reduce((s, v) => s + v, 0) / a.length;
      });
      const overall = data.monthly.length
        ? (100 * data.monthly.reduce((s, m) => s + m.win_rate * m.trades, 0)) / Math.max(1, data.monthly.reduce((s, m) => s + m.trades, 0))
        : null;
      const axis = { gridcolor: c("--border"), showline: true, linecolor: c("--muted") || c("--border"), mirror: true,
                     tickfont: { size: 11, color: c("--text") }, ticks: "outside", tickcolor: c("--muted") || c("--border") };
      const title = (text: string) => ({ text, font: { size: 12, color: c("--text") }, standoff: 6 });
      Plotly.react(node, [
        { type: "scatter", mode: "lines", name: "Equity (R)", x: data.equity.time, y: data.equity.r,
          line: { color: c("--buy"), width: 2 }, xaxis: "x", yaxis: "y" },
        { type: "scatter", mode: "lines", name: "Drawdown (R)", x: data.equity.time, y: data.equity.drawdown_r.map((v) => -Math.abs(v)),
          fill: "tozeroy", line: { color: c("--sell"), width: 1 }, xaxis: "x", yaxis: "y2",
          hovertemplate: "%{y:.1f}R below the high<extra></extra>" },
        { type: "bar", name: "R per month", x: months, y: data.monthly.map((m) => m.r),
          marker: { color: data.monthly.map((m) => (m.r >= 0 ? c("--pos") : c("--neg"))) },
          customdata: data.monthly.map((m) => [m.trades, Math.round(m.win_rate * 100)]),
          hovertemplate: "%{x|%b %Y}: %{y:+.1f}R, %{customdata[0]} trades, %{customdata[1]}% won<extra></extra>",
          xaxis: "x", yaxis: "y3" },
        { type: "scatter", mode: "lines", name: `Win rate (raw, last ${data.rolling.trades})`, x: data.rolling.time, y: raw,
          line: { color: c("--muted") || c("--border"), width: 1 }, opacity: 0.35, xaxis: "x", yaxis: "y4", hoverinfo: "skip",
          showlegend: false },
        { type: "scatter", mode: "lines", name: `Win rate, smoothed`, x: data.rolling.time, y: smooth,
          line: { color: c("--accent") || c("--buy"), width: 2.5, shape: "spline", smoothing: 1 }, xaxis: "x", yaxis: "y4",
          hovertemplate: "%{y:.0f}% won<extra></extra>" },
        { type: "scatter", mode: "lines", name: `R per trade, last ${data.rolling.trades}`, x: data.rolling.time,
          y: data.rolling.expectancy_r, line: { color: c("--buy"), width: 1.5, dash: "dot" }, xaxis: "x", yaxis: "y5" },
      ], {
        height: 860, margin: { l: 64, r: 64, t: 14, b: 36 }, paper_bgcolor: c("--surface"), plot_bgcolor: c("--surface"),
        font: { color: c("--text"), size: 11 }, showlegend: true, legend: { orientation: "h", y: -0.05 },
        hovermode: "x unified",
        xaxis: { ...axis, anchor: "y4" },
        yaxis: { ...axis, domain: [0.71, 1], title: title("equity (R)") },
        yaxis2: { ...axis, domain: [0.52, 0.67], title: title("drawdown (R)") },
        yaxis3: { ...axis, domain: [0.27, 0.48], title: title("R per month") },
        yaxis4: { ...axis, domain: [0, 0.23], range: [0, 100], title: title("won %") },
        yaxis5: { ...axis, domain: [0, 0.23], overlaying: "y4", side: "right", showgrid: false, mirror: false, title: title("R per trade"),
                  zeroline: true, zerolinecolor: c("--border") },
        shapes: [
          { type: "line", xref: "paper", x0: 0, x1: 1, yref: "y4", y0: 50, y1: 50,
            line: { color: c("--muted") || c("--border"), width: 1, dash: "dash" } },
          ...(overall != null ? [{ type: "line", xref: "paper", x0: 0, x1: 1, yref: "y4", y0: overall, y1: overall,
                                   line: { color: c("--accent") || c("--buy"), width: 1, dash: "dot" } }] : []),
        ],
        annotations: [
          { xref: "paper", x: 1, xanchor: "right", yref: "y4", y: 50, text: "50%", showarrow: false, font: { size: 10, color: c("--muted") } },
          ...(overall != null ? [{ xref: "paper", x: 0, xanchor: "left", yref: "y4", y: overall,
                                   text: `overall ${overall.toFixed(0)}%`, showarrow: false, yshift: 8,
                                   font: { size: 10, color: c("--text") } }] : []),
        ],
      } as never, { displaylogo: false, responsive: true });
    });
  }, [data]);
  return <div ref={el} />;
}
