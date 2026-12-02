# Condition editor: build a rule without typing

Every trigger, filter, exit signal and filter region is a *condition*: one line such as `RSI(14) crosses_below 30`.
Click any condition (or **+ add …**) and **Build a condition** opens.

## How to use it

1. **When**: choose what to watch: a price (*close*, *high*…), an indicator, or a chart pattern. Set its numbers
   (hover the **?** for what each means) and, if you need, **candles ago** (0 = the signal's own candle, 1 = the one
   before).
2. **Does this**: pick what it does: **crosses above**, **crosses below**, **is above**, **is below**, **is rising**,
   **is falling** or **is between**.
3. **Compare with**: **a number** (the quick buttons offer common levels such as 30 and 70) or **price or another
   indicator** (*close crosses above EMA(50)*). Rising and falling ask **over how many candles**.
4. The box at the bottom shows the condition as text and checks it: **✓ Understood**, and what it becomes for
   sells.
5. **Use this** puts it into the strategy.

```
RSI(14) crosses_below 30
close above EMA(200)
MACD(12,26,9).hist rising 3
```

!!! tip "Type it instead"
    If you know the language, **Type it instead** lets you write the line directly; the check underneath still tells
    you whether it's understood. Bands as bounds (*between the Bollinger bands*) need typing.

!!! tip "Patterns"
    Choose a chart pattern under **When** and the condition fires when the pattern **confirms** (the candle it completes
    on). Pick its bottom or top version for buys or sells.
