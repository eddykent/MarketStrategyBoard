# Chart: look at any instrument

A candle chart of any instrument on any timeframe, with indicators, patterns and filter regions drawn on it. It's for
looking around; signals have their own chart in their [pop-up](signal-popup.md).

## How to use it

1. Pick the **Instrument**: currency pairs, indices, metals, oil and shares are all in the list.
2. Pick a timeframe with the buttons (15m, 1h, 4h, D, W; shares have D and W).
3. Add things with **Indicators**, **Patterns** and **Filter regions** (see [the pickers](pickers.md)). Price-type
   indicators (moving averages, Bollinger bands…) are drawn over the candles; the rest (RSI, MACD…) get their own panel
   underneath.
4. Choose **Mid**, **Bid** or **Ask** prices. Mid is the usual chart; Bid and Ask show what selling and buying
   actually cost, which matters around the daily rollover when spreads widen.
5. **Pattern size** sets how many candles either side a swing needs before a pattern can use it: bigger finds larger
   patterns, and fewer of them.

| Mouse | Does |
|---|---|
| Drag | Pan |
| Scroll | Zoom |
| Double-click | Reset the view |
| Hover a pattern | Its name and quality |

!!! tip "Filter regions"
    A filter region shades the chart teal wherever a condition holds, for example *close above EMA(200)*. It's the
    quickest way to see when a filter would have let a signal through, before adding that filter to a strategy.

## Good to know

- Triangles mark where the selected strategy signalled: blue up for buys, red down for sells.
- News, the economic calendar and central-bank decisions appear as markers when Market Mood Board is running.
- More on reading what's drawn: [Read the charts](../guides/charts.md).
