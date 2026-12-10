# Is this strategy any good? Reading the track record

!!! plain "In plain words"
    **What it is:** for each strategy, how its signals went with the strategy's own stop and target, after the
    spread, next to a **coin flip**: the same stop and target entered on every candle.

    **Why it matters:** a strategy can beat random entries and still lose money, because every trade pays the spread.
    So you get two answers: *better than random?* and *makes money after costs?*

    **Where:** the **Track record** tab of a [signal's pop-up](../cards/signal-popup.md) (Backtest add-on).

## The table

| Row | What it is |
|---|---|
| ***name* (backtest, with filters)** | every signal the strategy would have created on the history, filters included |
| **Trigger alone (backtest, no filters)** | the same trigger with no filters |
| **Live (from the signal log)** | only the signals the board actually logged live, entered at the bid or ask seen at the time |
| **Coin flip (every candle)** | the same stop and target from every candle, same instruments, timeframes and sides |

| Column | Meaning |
|---|---|
| **Won** | the share of finished trades that hit the target first, with its likely range |
| **Trades** | how many trades finished (won or lost) |
| **Per trade** | the average result in R (1R = what was risked). Above 0 makes money; below 0 loses |

Hover over a row for its **verdict** in words, for example *"beats a coin flip, but still loses after spread
(-0.21R per trade)"*.

## How each trade is scored

1. **In** at the signal candle's close: buys at the ask, sells at the bid.
2. **Out** at the stop or the target, whichever comes first, within 50 candles. If one candle touches both, it counts
   as a **loss** (the board assumes the worst).
3. Neither within 50 candles: **expired**, left out of the win rate. Not enough candles yet: **still open**.

## Reading the verdict

- **Too few to judge:** fewer than 30 finished trades. Don't read anything into the numbers yet.
- **Beats a coin flip / worse / can't tell apart:** "beats" only when the *whole* likely range of the win rate is
  above the coin flip's. Small samples have wide ranges, so many strategies land on *can't tell apart*.
- **Makes money after spread / still loses / can't tell yet:** the same idea for the average R per trade.

!!! tip "Why the coin flip wins less than half the time"
    With the stop and target the same distance away, you might expect a coin flip to win 50%. It doesn't: you buy at
    the ask and sell at the bid, so the target is a little further away than it looks and the stop a little nearer.
    On short timeframes, where one ATR may be only a few pips, the spread is a big share of that distance and the coin
    flip can drop to around 40%. That's why the comparison always uses the same stop, target and spread.

## Do my filters help?

Compare the **Strategy** row with **Trigger alone**. If the filters don't raise the average R, they're only
throwing signals away. Check it on more than one stretch of history (see [finding strategies](finding-strategies.md)):
filters chosen by looking at the same history will always seem to help.

## By pattern quality

For pattern strategies the tab also splits trades by each quality measure into **lowest third, middle, highest
third**, e.g. the shortest third of double tops against the tallest third. If a measure matters, the thirds should
line up in order. See [chart and candlestick patterns](patterns.md).

!!! warning "Past results, not promises"
    A track record describes the past. Markets change, and a result that looked real can fade. Nothing here is advice.
