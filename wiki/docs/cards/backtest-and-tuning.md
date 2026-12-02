# Backtest, tune and stop modes (Backtest add-on)

Under a strategy in [Strategies](strategies.md), the Backtest add-on adds three panels.

## Backtest: how would these rules have done?

1. Open a strategy and scroll to **Backtest**.
2. **Run on**: **as found** (only the instruments and timeframes the strategy was made for) or **everywhere** (the same
   rules on every instrument and timeframe).
3. **Stop mode**: the strategy's own, or another one to compare.
4. **Run backtest**. When it's done you see the summary, the metrics in groups, and charts over time: the equity and
   drawdown, R per month, and a rolling win rate.

Every signal is taken with the strategy's own exits, after the spread. Results are in **R**: 1R is the amount at the
stop, so +0.1R per trade means a tenth of the risk gained on average.

!!! tip "Found versus everywhere"
    A real edge usually shows up beyond the charts it was found on. One that only lives on its own few charts is a
    warning sign.

## Tune: nudge the settings

**Tune** changes every setting of the strategy one step at a time (an indicator's period, a level, the stop and the
target) and keeps the changes that help, looking at the older part of the history only. The newer part stays unseen,
so you can check whether the tuned version still holds up there.

## Stop modes: what happens around the rollover?

Spreads widen around the daily rollover and big news, and a stop can be hit by the spread alone. **Stop modes** runs
the same signals with each way of handling the stop inside that window (15m and 1h trades):

| Mode | In the rollover / news window |
|---|---|
| **Normal broker stop** | The stop works as usual (the spread can trigger it). |
| **No stop in the window** | The stop is lifted until the window ends. |
| **Stop on the mid price** | The stop is judged on the mid price, not the bid or ask. |
| **Stop on candle close** | Only a candle closing beyond the stop counts. |
| **Close-based stop + disaster stop** | As above, plus a wider safety stop (set **Disaster stop**, for example 2x). |
| **Out before the window** | Trades are closed before it starts. |

**Compare** shows each mode's average and its worst cases (worst trade, drawdown) side by side.

!!! warning "A backtest is not a forecast"
    It shows how the rules did on the past, with costs. Read
    [Find strategies, and check they're not luck](../guides/finding-strategies.md) before trusting one.
