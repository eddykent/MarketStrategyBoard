# Divergences, bounces and breakouts

Two families of events you can use as **triggers** (the moment a strategy acts) or, for divergences, as
**filters** (something that must have happened recently).

## Divergences

A divergence is when price and an oscillator disagree between two swings.

| You'll see | Price | Oscillator | Usually means |
|---|---|---|---|
| <span class="buy">Bullish divergence</span> | lower low | higher low | selling is running out: a turn up |
| <span class="sell">Bearish divergence</span> | higher high | lower high | buying is running out: a turn down |
| <span class="buy">Hidden bullish</span> | higher low | lower low | a dip in an uptrend ending |
| <span class="sell">Hidden bearish</span> | lower high | higher high | a rally in a downtrend ending |

Available for **RSI**, **MACD** (line and histogram), **Stochastic** and **CCI**: `RSIDiv`, `MACDDiv`,
`MACDHistDiv`, `StochDiv`, `CCIDiv`.

### As a trigger

```
RSIDiv.bull above 0
```

Fires on the candle that **confirms** the second swing: by default 5 candles after it, because a swing low
can only be called once price has risen for a few candles after it. Charts draw the divergence as a line
joining the two swings, and show the oscillator underneath.

!!! tip "Add a zone filter"
    A classic bullish divergence happens when the oscillator is low. Pair the trigger with a filter such as
    `RSI below 40`. Sells are mirrored for you (`RSIDiv.bear above 0` with `RSI above 60`).

### As a filter

The last setting, `keep`, holds a divergence on for that many candles:

```
RSIDiv(14,5,60,10).bull above 0
```

means "a bullish RSI divergence in the last 10 candles". Use it to only take another trigger's buys after a
divergence.

### Settings

`RSIDiv(n, order, max_gap, keep)`: RSI length (14), how many candles each side make a swing (5), the most
candles between the two swings (60), and how long to hold it on (1 = the event only). MACD versions start with
MACD's own three settings (12, 26, 9).

## Bounces, breakouts, retests and fakeouts

At support and resistance, four things can happen:

| Event | For buys | For sells |
|---|---|---|
| **bounce** | dips to support, closes back above it as an up candle | rises to resistance, closes back below it as a down candle |
| **break** | closes clearly above resistance (a breakout) | closes clearly below support (a breakdown) |
| **retest** | after a breakout, returns to the broken level and holds | the same, after a breakdown |
| **fakeout** | pokes well below support, closes back above | pokes well above resistance, closes back below |

Levels come from:

- `SRPlay`: support and resistance zones built from past swing highs and lows
- `PivotPlay`: today's floor pivots (P, R1-R3, S1-S3), from yesterday's range
- `PivotPlayW`: this week's pivots

```
PivotPlay.retest_bull above 0
```

!!! info "Clearly means half an ATR"
    A break must close more than **0.5 ATR** through the level (ATR = the typical candle size), so small pokes
    don't count. Change it with the `margin` setting; `touch` (0.15 ATR) is how close a bounce must come.

## In the strategy finder

The finder tries every one of these as a trigger. Bullish divergences, bounces and fakeouts are labelled
**reversal**; hidden divergences, breakouts and retests are **momentum**. Divergences "in the last 10 candles"
are tried as filters.

!!! warning "Events, not strategies"
    On their own, none of these events has shown a reliable edge in our tests. They're building blocks:
    combine them with filters and let the backtests judge.
