# Indicators, patterns and filter regions

Three pickers add things to the [chart](chart.md) or to a strategy.

## Add an indicator

1. Click **+ Add indicator**.
2. Choose one from the list on the left; its description and settings appear on the right.
3. Change the settings if you like (the defaults are the common ones), then **Add**.

Price-type indicators (moving averages, bands, pivots) are drawn on the candles; oscillators (RSI, MACD, Stochastic…)
get a panel of their own.

## Add a pattern

1. Click **+ Add pattern**.
2. Pick a pattern: double and triple tops and bottoms, head and shoulders (and inverse), triangles (ascending,
   descending, symmetrical), wedges, channels, rectangles, broadening formations, or a harmonic (Gartley, Bat,
   Butterfly, Crab, Deep Crab, Cypher).
3. **Add**. Patterns are drawn as shapes on the candles, both directions; hover one to see its quality.

## Add a filter region

A filter region shades the chart wherever a condition holds, so you can see when a filter would have let signals
through.

1. Click **+ Add filter region**.
2. Type a condition or click one of the **Examples** (*close above EMA(200)* · *RSI(14) below 30* ·
   *Aroon(25).up above 70* · *ATR(14) rising 3* · *MACD(12,26,9).hist above 0*).
3. Choose the timeframe it's read on: the chart's own, one up, two up, or a fixed one.
4. **Add**. The chart shades teal wherever it's true.

!!! tip "From a region to a filter"
    When a region looks useful, add the same condition as a filter in [Strategies](strategies.md): it's exactly the
    same language.
