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
                <th scope="row">{INFO[k]?.[0] ?? k}</th><td className="num">{fmt(k, v)}</td>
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
      Plotly.react(node, [
        { type: "scatter", mode: "lines", name: "Equity (R)", x: data.equity.time, y: data.equity.r,
          line: { color: c("--buy"), width: 2 }, xaxis: "x", yaxis: "y" },
        { type: "scatter", mode: "lines", name: "Drawdown (R)", x: data.equity.time, y: data.equity.drawdown_r,
          fill: "tozeroy", line: { color: c("--sell"), width: 1 }, xaxis: "x", yaxis: "y2" },
        { type: "bar", name: "R per month", x: months, y: data.monthly.map((m) => m.r),
          marker: { color: data.monthly.map((m) => (m.r >= 0 ? c("--pos") : c("--neg"))) },
          customdata: data.monthly.map((m) => [m.trades, Math.round(m.win_rate * 100)]),
          hovertemplate: "%{x|%b %Y}: %{y:+.1f}R, %{customdata[0]} trades, %{customdata[1]}% won<extra></extra>",
          xaxis: "x", yaxis: "y3" },
        { type: "scatter", mode: "lines", name: `Win rate, last ${data.rolling.trades}`, x: data.rolling.time,
          y: data.rolling.win_rate.map((w) => w * 100), line: { color: c("--accent") || c("--text"), width: 1.5 }, xaxis: "x", yaxis: "y4" },
        { type: "scatter", mode: "lines", name: `R per trade, last ${data.rolling.trades}`, x: data.rolling.time,
          y: data.rolling.expectancy_r, line: { color: c("--buy"), width: 1.5, dash: "dot" }, xaxis: "x", yaxis: "y5" },
      ], {
        height: 560, margin: { l: 50, r: 50, t: 10, b: 30 }, paper_bgcolor: c("--surface"), plot_bgcolor: c("--surface"),
        font: { color: c("--text"), size: 11 }, showlegend: true, legend: { orientation: "h", y: -0.06 },
        hovermode: "x unified",
        xaxis: { gridcolor: c("--border"), anchor: "y4" },
        yaxis: { domain: [0.62, 1], gridcolor: c("--border"), title: { text: "equity R" } },
        yaxis2: { domain: [0.5, 0.6], gridcolor: c("--border"), title: { text: "dd" } },
        yaxis3: { domain: [0.25, 0.46], gridcolor: c("--border"), title: { text: "R / month" } },
        yaxis4: { domain: [0, 0.21], gridcolor: c("--border"), title: { text: "won %" } },
        yaxis5: { domain: [0, 0.21], overlaying: "y4", side: "right", showgrid: false, title: { text: "R/trade" },
                  zeroline: true, zerolinecolor: c("--border") },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, yref: "y5", y0: 0, y1: 0,
                   line: { color: c("--muted") || c("--border"), width: 1, dash: "dot" } }],
      }, { displaylogo: false, responsive: true });
    });
  }, [data]);
  return <div ref={el} />;
}
