# Problems and questions

!!! plain "In plain words"
    **What this is:** the things that most often look wrong, why they happen, and what to do. If something isn't here,
    the [glossary](reference/glossary.md) may explain the word that's confusing you.

## The board

??? question "The top bar's *Data up to* time is old."
    The board downloads new candles just after each 15-minute candle closes (or straight away with **Refresh now**).
    If *Data up to* stays old:

    - **Weekend or holiday:** currency markets are closed from Friday evening to Sunday evening (UTC). Nothing is wrong.
    - **No internet, or the data source is down:** it tries again on the next candle. Open [Data feeds](cards/data-feeds.md)
      to see which feed failed and its message.
    - **Token problem:** check the token in `settings.toml` (OANDA > Manage API Access). It stays on your computer.

??? question "No signals at all."
    Signals only come from **live** strategies on **completed** candles. Open [Strategies](cards/strategies.md) and
    check at least one strategy has **Run live** ticked. In [Signals](cards/signals.md), try **Last 4** or **Last 8**
    and untick **All filters pass only**.

??? question "My broker's chart shows a crossing, but there's no signal."
    Signals only come from **closed** candles. A crossing on a candle that's still forming (as many charting tools
    show) can undo itself before the close, and then there's no signal. That's deliberate: a signal on this board
    never appears and then disappears. Check too that the strategy's filters passed (**All filters pass only**).

??? question "A filter says 'ignored: no news'."
    The filter needs data from Market Mood Board and there was none for that time (it wasn't running, or the date is
    before its history). The filter was skipped rather than blocking the signal. See
    [news, positioning and economic data](guides/outside-data.md#when-theres-no-data).

??? question "Currency strength or news filters are empty for an index, gold or a share."
    They only make sense for currency pairs, so they're left empty rather than guessed. See
    [which filters apply](guides/instruments.md#which-filters-apply).

??? question "The board is slow, or my computer's memory is high."
    The first scan after starting, and the first track record of each strategy, take longest; later ones reuse what
    was worked out. Five years of history for 100+ instruments uses a lot of memory: lower `board_days` (what the live
    board loads) in `settings.toml` and restart. Backtests keep using all of `history_days`.

## Backtests and the finder (Backtest add-on)

??? question "Why does the coin flip win less than 50%?"
    Because of the spread: you buy at the ask and sell at the bid, so the target is a little further away and the stop
    a little nearer than they look. See [the track record](guides/track-record.md).

??? question "My strategy wins 55% but loses money."
    The win rate isn't the whole story. With a stop and target the same distance away, the spread means each win is
    smaller than each loss. Judge a strategy on its average result per trade (in R), not on its win rate.

??? question "The finder's best strategy looked great, then did badly on the test data."
    That's the finder doing its job. With thousands of combinations, the best one on old data is usually the luckiest.
    Only trust finds that also hold on the test data, beat the null test's luck line, and survive walk-forward. See
    [finding strategies](guides/finding-strategies.md).

??? question "The computer restarted during a long search."
    A **finished** search is saved to disk and comes back after a restart (under **Past runs**, kept for 10 days; the
    newest 5 are always kept). A **paused** search is saved too and can be resumed. A search interrupted while it was
    running may have to start again, except the walk-forward check, which carries on from its last finished window.
    For very long searches, pause before shutting the computer down.

??? question "Backtest results changed after an update."
    Each signal in the log records the version of the board that produced it. A change to an indicator or to the fill
    rules changes backtests over the same history; live signals already logged never change.

## Using the results

??? question "Is anything here a recommendation to trade?"
    No. The board shows what rules found in past and current data. It doesn't know your circumstances. Trading on
    margin can lose more than you put in.
