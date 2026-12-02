# Currency strength: which currencies are strong right now?

A heat map of the eight major currencies on every timeframe. Strong currencies are blue, weak ones red.

## How to read it

- **Rows** are currencies (USD, EUR, GBP, JPY, CHF, AUD, NZD, CAD); **columns** are timeframes (15m, 1h, 4h, D, W).
- Each cell runs from **−100** (weakest) to **+100** (strongest). It compares the currency against all the others,
  so a strong USD means "the dollar is rising against most of its pairs", not just against one.
- The newest candle on each timeframe may still be forming, so the right-hand cells can move until it closes.

## How to use it

1. Pick how strength is measured with the switch: **RSI** (the default) or **Stochastic**. Both read the same
   candles; Stochastic reacts a little faster.
2. Look for a currency that is strong on several timeframes and one that is weak: their pair is where the move is.
3. **Click a currency** to show only its pairs in [Signals](signals.md). Click the × on the filter to clear it.

!!! tip "Agreeing timeframes"
    A currency strong on 15m but weak on 4h and D is a short-term bounce, not a trend. Signals that agree with the
    strength on their own timeframe *and* the next one up are marked as agreeing in the signal list.

## Examples

*Illustration only.* USD is +60 on 1h, 4h and D; JPY is −55 on the same. USD/JPY buy signals agree with the
strength; a sell signal on USD/JPY goes against it, and its pop-up says so in the strength verdict.
