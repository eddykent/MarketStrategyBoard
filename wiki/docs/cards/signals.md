# Signals: what did my strategies just find?

Every signal your live strategies found on the newest candles, ranked, with the patterns that are about to confirm.

## How to use it

1. Choose how far back to look with **Last 1 / 2 / 4 / 8 / 16** candles. *Last 1* shows signals from the newest
   completed candle of each timeframe; *Last 4* from any of the newest four.
2. Tick **All filters pass only** to hide signals where one of the strategy's filters disagreed.
3. Click a **column heading** to sort by it (click again to reverse). **Reset to newest first** puts it back.
4. **Click a row** to open its [pop-up](signal-popup.md): the chart, the filters and the plan.
5. Click a currency in [Currency strength](currency-strength.md) to see only that currency's pairs.

| Column | Meaning |
|---|---|
| **Closed** | When the signal's candle closed: the first moment it could be seen. |
| **Instrument**, **TF** | The pair (or index, metal, share) and its timeframe. |
| **Side** | **BUY** (blue) or **SELL** (red). |
| **Signal** | What fired, for example *RSI dip* or *Double bottom*. |
| **Filters** | How many of the strategy's filters passed. |
| **Stop loss**, **Take profit** | The prices from the strategy's exits. |

!!! tip "Signals never change afterwards"
    A signal only comes from a *completed* candle, so once it's on the list it stays exactly as it is. If you see one
    "appear late", it's because its candle has only just closed.

## Forming patterns

**Show forming** adds patterns whose shape is complete but which haven't confirmed yet. They're listed first, in their
own group (*nearest to confirming first: not signals yet*), with **BUY?** or **SELL?** and how far price is from the
line it has to close through: *0.4 ATR to confirm* means 0.4 of a typical candle's range away.

A forming pattern becomes a real signal only if a candle closes through its line. Many never do.

## History, export and import

- The **History** tab lists every signal logged on this computer: see [Signal history](signal-history.md).
- **Export** and **Import** (Backtest add-on) save the log as a file or bring someone else's in: see
  [Export and import signals](export-import.md).

!!! note "Nothing found?"
    *No signals match* means none of the live strategies fired on the chosen candles. Try **Last 4** or **Last 8**, untick
    **All filters pass only**, or switch more strategies on in [Strategies](strategies.md).
