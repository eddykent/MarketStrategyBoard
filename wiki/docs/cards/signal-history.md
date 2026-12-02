# Signal history: every signal so far

The **History** tab of the Signals card lists every signal this computer has logged, newest first. With the Backtest
add-on, each one also shows how it went.

## How to use it

1. Open **Signals → History**.
2. Type in the search box to find an instrument, a signal or a strategy.
3. Narrow it with **All strategies** (pick one) and **Any result** (*Won*, *Lost*, *Still open / unknown*).
4. Read the result column: won and lost trades in R (1R = the amount at the stop).

!!! tip "Live versus backfill"
    Signals logged as they happened are **live**: each has the moment it was first seen and the bid/ask at that moment.
    Signals worked out later from the history are **backfill**. Imported ones (from someone else's file) are kept
    apart as **imported** and never mixed into your own record.

## Good to know

- Results come with the MarketStrategyBoard Backtest add-on. Without it the list still shows every signal.
- After each refresh the results you saw are shown straight away while the newest candles are scored in the background.
- A signal is *still open* until its stop or target is hit (or its time runs out).
