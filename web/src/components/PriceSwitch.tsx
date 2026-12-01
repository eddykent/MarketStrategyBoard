import type { Chart } from "../api";
import type { PriceView } from "../chartFigure";

/** Mid / Bid / Ask: which prices the candles are drawn from (Kept #203, Edward 2026-11-25: "BID and ASK data on the
 *  charts ... as a switchable tab (like the currency strength switchable tab)"). Hidden when the source has no
 *  bid / ask (shares, CSV data). */
export function PriceSwitch({ chart, price, onPrice }: { chart: Chart | null; price: PriceView; onPrice: (p: PriceView) => void }) {
  if (!chart?.candles.bid || !chart.candles.ask) return null;
  return (
    <div className="segmented" role="group" aria-label="Prices the candles show"
         title="Candles from the mid price, or the bid (what you sell at) or the ask (what you buy at). Indicators stay on the mid.">
      {(["mid", "bid", "ask"] as PriceView[]).map((p) => (
        <button key={p} aria-pressed={price === p} onClick={() => onPrice(p)}>
          {p === "mid" ? "Mid" : p === "bid" ? "Bid" : "Ask"}
        </button>
      ))}
    </div>
  );
}
