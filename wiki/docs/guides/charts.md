# Read the charts

Every signal has a chart, and the **Chart** card shows any pair and timeframe with the indicators, patterns and
filter regions you choose.

## How to use it

1. In the **Chart** card pick a **pair** and a **timeframe** (15m to W).
2. **+ Add indicator** draws it over the candles (price-type indicators like EMA or Bollinger) or in its own panel
   underneath (oscillators like RSI or MACD).
3. **+ Add pattern** draws chart patterns as labelled shapes: hover one for its quality numbers.
4. **+ Add filter region** shades the chart wherever a condition holds, e.g. `close above EMA(200) @ D`.
5. Drag to pan, scroll to zoom, double-click to reset. Every panel scrolls and zooms together.

## Pattern size

**Pattern size** sets how many candles each side a swing point needs before a pattern can use it:

| Pattern size | Swing needs | You see |
|---|---|---|
| small (5) | 5 candles each side | many small patterns |
| medium (10) | 10 | fewer, wider patterns (default) |
| large (15), very large (25) | 15, 25 | the big shapes only |
| as set | the pattern's own setting | exactly what you picked |

It only changes the patterns you add to this chart; a signal's own chart always shows the pattern that made it.

## Keys and panels

Each panel has its **own key** in its top-left corner, so a colour only means something inside its own panel.
Panels are framed and spaced apart; they all share the time axis.

## Signal charts

Click a signal to see its chart: the candle it fired on is highlighted, large triangles mark other times the same
trigger fired, small ones the rest of its strategy. A strip under the candles shows each filter: coloured where it
would pass, grey where it would block. News markers sit above the candles and scheduled releases are amber lines.

!!! tip "Track record says “updating”?"
    After each 15-minute refresh the track record shows its last answer straight away, marked **updating**, while
    the board works out the newest candles in the background. Look again in a minute.
