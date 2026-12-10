# Chart and candlestick patterns

!!! plain "In plain words"
    **What it is:** the board finds the classic shapes traders look for (double tops, head and shoulders, triangles,
    harmonics, engulfing candles and more), shows them on the chart, and can use them as triggers or filters.

    **Why it's careful:** a pattern only counts once it's **confirmed**, usually by a candle closing through its key
    line. Until then it's a *forming* pattern you can watch, not a signal.

    **What you get with each one:** measurements of how clean it is, and how it compares with every other pattern of
    its kind, so you can test whether neat patterns do better than scruffy ones.

## The two kinds

| Kind | Made of | Examples |
|---|---|---|
| **Candlestick patterns** | one to three candles | engulfing, pin bar (hammer, shooting star), morning and evening star, three soldiers, marubozu, inside-bar breakout |
| **Chart patterns** | swing highs and lows over tens of candles | double and triple tops and bottoms, head and shoulders, triangles, wedges, channels, rectangles, broadening formations, six harmonic patterns |

Every one is listed with its settings in [every indicator, pattern and filter](../reference/indicators.md#candlestick-patterns).

## Using them in a strategy

Each pattern gives **1** on the candle it completes and 0 otherwise, with a buy side and a sell side:

```
DoubleExtreme.bottom crosses_above 0.5      a double bottom just confirmed (buy; the sell version is .top)
Engulfing.bull above 0                       a bullish engulfing candle on this candle
TrianglesWedges.bull above 0                 any triangle or wedge broke upwards
```

The **families** fire when any of their members does, so one rule covers many patterns:

| Family | Members |
|---|---|
| `TrianglesWedges` | triangles and wedges |
| `Harmonics` | the six harmonic patterns |
| `OtherPatterns` | triple tops and bottoms, head and shoulders, channels, rectangle, broadening |
| `ReversalCandles` | engulfing, pin bar (hammer, shooting star), morning and evening star: each after a move the other way |
| `MomentumCandles` | three soldiers or crows, marubozu, inside-bar breakout: each going with the move |

The strategy finder searches the families (5 choices) instead of the 23 patterns one by one. That means fewer
combinations, and each family has more trades to judge it on than any one pattern. The single patterns are still there
for your own strategies and for tuning a find afterwards.

As a **filter**, use the `keep` setting on candlestick patterns: `Engulfing(0.3,5,3).bull above 0` means "a bullish
engulfing candle in the last 3 candles", and `ReversalCandles(5,3).bull above 0` means "any bullish reversal candle
in the last 3 candles".

## When does a pattern fire?

- **Swings are only known later.** A peak is only a peak once price has come down after it, so a swing is used from
  a few candles after the peak (the pattern's *swing size* setting, 5 by default).
- **Shapes fire on a close through their line:** below the neckline for a double top, out of a triangle in the
  direction of the break.
- **Harmonics fire when their last point (D) is confirmed:** they're reversal ideas at D.
- **Time limit:** if price doesn't break the line within a set number of candles, or makes a new extreme first, the
  pattern is dropped.

## Forming patterns

Tick **Show forming** in [Signals](../cards/signals.md) to see shapes that are complete but not yet confirmed. To
keep the list short, only these are shown: price within about 1 ATR of the line, the shape recent, and at least 2
ATR tall. They're marked **BUY?** or **SELL?** with the distance still to go. Many never confirm.

## Quality: is this a good example?

A confirmed pattern's pop-up has a **Quality** tab. Each measure is shown as a raw value (sizes in ATR) and a
**percentile**: *82nd percentile* means it's bigger than 82% of the same patterns found on that timeframe across
all instruments.

| Group | Measures | A "clean" pattern has |
|---|---|---|
| **Accuracy** | how equal the peaks are; how evenly spaced the swings are; for harmonics, how close each ratio is to its ideal | small errors |
| **Clarity** | height; the smallest swing in it; closes that broke its lines early | tall, with no early breaks |
| **Context** | the move into the pattern, and whether there was a trend before it | a trend for it to reverse (or continue) |
| **Projection** | target, a stop just beyond the pattern, and the reward:risk between them | a sensible reward:risk |
| **Breakout** | how far the breaking candle closed past the line; how big that candle was; for triangles, how close to the point the lines meet | a decisive break |

!!! tip "Separate measures on purpose"
    There's no single "pattern score". A score would need weights, and weights picked by looking at past results tend
    to fit luck. Test one measure at a time instead: the [track record](track-record.md) splits pattern trades into
    the lowest, middle and highest third of each measure.

## Good to know

- **Patterns don't predict by themselves.** On a year of currency data, plain double tops and bottoms (1 ATR stop and
  target) won about as often as a coin flip. Their use, if any, is in combination with filters and quality.
- Three nearly equal peaks can show as two overlapping double tops.
- The board draws only the pattern that created a signal in that signal's chart; the main chart can show them all.
