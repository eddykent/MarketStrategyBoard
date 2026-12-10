# Glossary

!!! plain "In plain words"
    **What this is:** every word the board uses, explained in one or two sentences, A to Z. If a page uses a word you
    don't know, it should be here.

**Add-on (Backtest add-on):** the paid part of MarketStrategyBoard: track records, backtests, tuning and the
strategy finder. Without it the board still finds and logs signals.

**As of:** "the latest value that was known at that time". A filter on the 4-hour chart, checked for a 1-hour signal,
uses the last 4-hour candle that had already *closed*, never the one still forming.

**Ask, bid:** the two prices a broker quotes. You **buy at the ask** (the higher one) and **sell at the bid** (the
lower one). The chart usually shows the middle price.

**ATR (Average True Range):** the typical size of one candle, from high to low, including any gap from the previous
close. The board measures stops, targets and pattern sizes in ATR so one rule works on every instrument: "1.5 ATR"
is a small distance on a calm chart and a big one on a wild chart, but always the same *in market terms*.

**Backfill:** signals worked out later from past candles, instead of being seen live. Kept apart from live signals,
because a backfill can't know the real moment or price you'd have seen.

**Backtest:** replaying a strategy over past candles to see how its trades would have gone, after the spread.

**Base and quote currency:** in EUR/USD, EUR is the base and USD the quote. The price is how many US dollars one
euro costs. Good news for the euro pushes EUR/USD up; good news for the dollar pushes it down.

**Bull, bear:** bull = expecting a rise (a buy idea); bear = expecting a fall (a sell idea). Pattern and divergence
outputs are named `.bull` and `.bear`.

**Candle:** one bar of the chart: the open, high, low and close over one period (15 minutes, 1 hour...).

**Coin flip:** the board's yardstick for "is this better than random?" The same stop and target, entered on every
candle of the same instruments, timeframes and directions. See [the track record](../guides/track-record.md).

**Condition:** one rule, written as a short sentence: `RSI(14) crosses_below 30`, `close above EMA(200)`. Triggers,
filters and exit signals are all conditions.

**Confirmed:** a swing or pattern that can no longer change. A swing high is confirmed once enough candles after it
are lower; a double top once a candle closes below its neckline.

**COT (Commitments of Traders):** a weekly US report of how large speculators are positioned in currency futures.

**Crossing (`crosses_above`, `crosses_below`):** true only on the candle where one thing goes from below to above
another (or the reverse). Compare **state** (`above`, `below`), which is true for as long as it holds.

**Currency strength:** how strong each of the 8 major currencies is right now, worked out from all 28 pairs at once.

**Design and test data:** the strategy finder picks strategies on the older part of the history (design) and then
shows how they did on the newer part they never saw (test). If a find only worked on design data, it was probably luck.

**DSR (deflated Sharpe ratio), "Real?":** the chance a strategy's result isn't just luck, allowing for how many
strategies were tried to find it. Try 10,000 strategies and the best one looks great by chance; the DSR corrects for that.

**Exit signal:** a condition that closes an open trade early, before its stop or target, e.g. `RSI(14) crosses_above 70`.

**Expired:** a trade that reached neither its stop nor its target within 50 candles.

**Filter:** a condition that must be true at the moment a trigger fires, or the strategy doesn't create a signal,
e.g. "only buy when the daily close is above EMA(200)". A filter can look at another timeframe.

**Forming pattern:** a chart pattern whose shape is complete but which hasn't been confirmed yet. Not a signal; many
never confirm.

**Indicator:** a calculation on the candles (RSI, EMA, ATR...). Indicators are used in conditions; they're never
judged on their own. See [every indicator](indicators.md).

**Instrument:** anything the board watches: a currency pair, an index, a metal, oil or a share.

**Live:** a signal the board saw within 30 minutes of its candle closing, with the bid and ask at that moment.

**Look-ahead:** using information that wasn't available yet. The board is built never to do it; a backtest that did
would look much better than real trading could.

**Mirror:** you write each rule for buys and the board makes the sell version: "crosses below 30" becomes "crosses
above 70", "above the lower band" becomes "below the upper band".

**Neckline:** the line a pattern has to close through to be confirmed, e.g. the low point between the two peaks of
a double top.

**Null test:** the finder's luck check: run the same search on random prices, where nothing can really work, and see
how good the best find looks anyway. Real finds must beat that "luck line".

**Pip:** the usual small price step of a currency pair: 0.0001 (0.01 for pairs with the yen).

**Pivot points:** levels worked out from yesterday's (or last week's or month's) high, low and close, which many
traders watch.

**R:** the amount you risk on a trade, the distance to your stop. A trade that wins twice what it risked is +2R; a
loss at the stop is -1R. Results in R compare fairly across instruments and position sizes.

**Repainting:** a signal that appears on an unfinished candle and then disappears before the candle closes. The
board only uses closed candles, so its signals never repaint.

**Signal:** what a strategy creates when its trigger fires and every filter agrees: one event on one instrument,
timeframe and candle, with its reasons and a stop and target.

**Spread:** the gap between the ask and the bid: what one round trip costs. It's charged on every backtest trade.

**Stop (stop loss), target (take profit):** the prices where a trade is closed at a loss or at a profit. Set by the
strategy's exits, in ATR, pips, an indicator level, or (targets) a multiple of the stop.

**Stop mode:** how the backtest treats stops during the minutes when spreads blow out (the daily rollover and big
news). See [Backtest, tune and stop modes](../cards/backtest-and-tuning.md).

**Strategy:** a recipe: one or more triggers, any filters, and exits. Strategies are what get judged.

**Swing high, swing low:** a peak or a trough: a candle whose high is the highest (or low the lowest) of the candles
on each side. Patterns, divergences and support and resistance are all built from swings.

**Support, resistance:** price areas where buying (support) or selling (resistance) has stopped moves before.

**Timeframe:** the period of each candle: 15m, 1h, 4h, D (daily), W (weekly).

**Track record:** how a strategy's signals went, with its own stop and target, after the spread, compared with a
coin flip. See [the track record](../guides/track-record.md).

**Trigger:** the condition that marks the moment of a signal, e.g. `RSI(14) crosses_below 30`. Usually a crossing.

**Walk-forward:** checking a search fairly over time: pick the best strategy on one stretch of history, test it on
the next stretch, move on and repeat.

**Win rate:** the share of finished trades that reached their target. On its own it says little: a 2R target can make
money winning 40% of the time, and a 1:1 trade can lose money winning 48%.
