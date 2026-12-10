# Strategy finder (Backtest add-on)

Open **Strategies → Find strategies…**. The finder tries many combinations of triggers, filters and exits for you,
ranks them on the older part of the history, and tests the best ones on the newer part it never saw while choosing.

## How to use it

1. Pick a **Risk** preset: **Cautious**, **Balanced** or **Bold** (it sets the stops, targets and cuts below).
2. Pick an **Algorithm**: **Random sample** (a fair, shuffled sample of every combination: the honest baseline),
   **Local search** or **Genetic** (guided searches that improve on what scored well).
3. Adjust what to try:

    | Setting | What it does |
    |---|---|
    | **Stop losses**, **Targets** | The stops (in ATR) and targets (in multiples of the risk) to try. |
    | **Timeframes**, **Instruments** | Where to search. |
    | **Backtest window** | How much history to use (newest part). All history gives the most trades. |
    | **Triggers**, **Filters** | Up to how many of each per strategy, and from which list. |
    | **Exit signals** | Without, with, or both. |
    | **Stop mode**, **Rank on** | How stops behave; what "best" means (average R, a cautious lower bound, Sharpe, win rate). |
    | **Cuts** | Minimum trades and maximum drawdown: finds that fail are listed after the ones that pass, with a badge. |
    | **Max combinations** | How many to try (empty = all of them). |
    | **Workers** | How many processes search side by side. More is faster but uses more memory. |
    | **Walk-forward**, **Cost check** | Extra checks after the search (see the guide). |
    | **Drop duplicates** | Leaves out triggers and filters that are nearly the same (% alike). |
    | **Show** | How many of the best finds to list. |

4. Click **Find strategies**. Progress shows how far it is, the memory and CPU it's using, and lets you **Pause**
   (it's saved, even across a restart), **Resume**, or **Stop and show results** (ranks what it has tried so far).
   Pausing waits for the current batch to finish, so it can take a moment.

    !!! tip "Pause doesn't show results; Stop does"
        A paused search just waits. To see what it has found, click **Stop and show results**. That ends the
        search: it can't carry on afterwards.

    !!! tip "Fewer workers"
        While a search is paused, the box next to **Resume** sets how many workers it carries on with. Fewer
        workers leave more of the computer free, and the search runs slower.
5. Look at the results. **Save** a find to turn it into a strategy (switched off), then backtest it everywhere.
6. Every finished search is kept on disk, so its results are still there after a restart: the newest is shown
   when the board starts. Pick an older one under **Past runs** and click **Show**. Runs older than 10 days are
   deleted, but the newest 5 always stay.

## The null test

Under the results, **Null test** runs the same search on prices with no edge (each candle's direction flipped at
random, or the candles shuffled), several times. The best of each run shows how good *luck* looks: a real find must
clearly beat it.

!!! warning "Many tries, many lucky finds"
    The more combinations you try, the better the best one looks by chance. Judge finds by the unseen test period,
    walk-forward and the null test. More in
    [Find strategies, and check they're not luck](../guides/finding-strategies.md).
