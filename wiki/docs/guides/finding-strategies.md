# Find strategies, and check they're not luck

The strategy finder (backtest add-on) tries thousands of trigger, filter and exit combinations and ranks them on
older data. Three checks then tell you whether the best ones are worth your attention or just the luckiest of many
tries: the **null test**, **walk-forward** and the **cost check**.

!!! warning "The finder always finds something"
    From thousands of tries, the best one always looks good on the data it was picked on, even on prices that
    follow no pattern at all. That's why the board splits history into **design** (older, used for picking) and
    **test** (newer, never seen while picking), and why these checks exist. Trust a find only when it passes them.

## How to use it

1. Open the **Backtest** tab and find the **Strategy finder**.
2. Pick the **timeframes**, the **backtest window** (more history = more trades = a fairer test) and how many
   **combinations** to try.
3. Optionally tick **Walk-forward** and **Cost check** (below). Press **Start**.
4. When it finishes, read the table: **Design R** is how a find did on the older data it was picked on; **Test R**
   is how it did on the newer data it never saw; **Real? (DSR)** is the chance it isn't just luck, allowing for how
   many combinations were tried (95% or more shows in green).
5. Then run the **Null test** with the same settings, and compare.

## The null test: what does luck look like?

Under the finder, open **Null test**, choose how many **runs** (10 is a good start) and press **Run the null test**.
It runs your exact search on prices that can't be predicted, again and again, and records the best find each time.

| Random prices | What it keeps | When to use it |
|---|---|---|
| **flip** (recommended) | every real candle's size, wicks, spread and time of day; only its direction is random | most of the time |
| **shuffle** | every real candle, in a random order | a harsher test |

Read the result as a **luck line**: "on random prices, the best find still showed about +X R per trade on design
data". If your real search's best find doesn't clearly beat that (the box tells you how many random runs it beats),
it's within what luck produces.

!!! tip "Same settings, or it's not a fair comparison"
    The null test uses the settings currently in the finder form. Change a setting and the luck line changes too:
    more combinations means luckier-looking best finds.

## Walk-forward: does picking on the past pay later?

Tick **Walk-forward: after the search** and choose the **design** and **test** lengths (defaults: 730 and 182 days).
After the search the board rolls through the history: it picks the best find on each design period and trades
**that** find on the next test period, which it never saw; then it steps forward and repeats.

The table shows each fold's pick and its result on the next period, and a verdict:

- **holds up**: the picks made money on unseen periods in most folds;
- **doesn't hold up**: picking the best on past data didn't pay on the next period.

!!! tip "Use enough history"
    Each fold needs design + test days of history. With 5 years and the defaults you get about 6 folds. Set the
    backtest window to all the history, or shorten the folds.

## The cost check: is the spread eating it?

Tick **Cost check: also score with no spread**. After the search the board scores the same trades again as if
trading cost nothing, and shows:

- how much **R per trade the spread takes** on each timeframe (it's usually much bigger on short timeframes,
  because stops are tighter);
- each best find's design and test R **with no costs** next to its real R.

A find that only works with no costs has a real but too-small edge: it might work on a longer timeframe, where
costs matter less.

## Settings

| Setting | Default | What it does |
|---|---|---|
| Walk-forward | off | after the search, re-pick on rolling periods and trade each pick on the next |
| Design / test days | 730 / 182 | the length of each fold's picking and trading periods |
| Cost check | off | also score every trade with no spread (takes about twice as long) |
| Null test runs | 10 | how many searches on random prices |
| Random prices | flip | flip (keeps real candles, random direction) or shuffle (random order) |

## Speed

The board remembers what it has worked out. Running the finder again, trying more filters or exits, or searching
after a day of new candles only works out what's new, so trying many ideas is quick. A first search on years of
history takes a few minutes.

!!! warning "Tests, not promises"
    These checks make results more trustworthy; they can't promise future results. Past performance on any data,
    random or real, says nothing certain about the next trade.
