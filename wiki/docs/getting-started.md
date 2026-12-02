# Getting started

## First run

1. Install it and add your data source's token to `settings.toml` (copied from `settings.example.toml`). The token
   stays on your computer.
2. Download the history once: `python -m marketstrategyboard update` (about a minute for a year of 15-minute candles).
3. Start the dashboard: `python -m marketstrategyboard serve`. It opens in your browser at http://127.0.0.1:8765 and
   refreshes by itself after every 15-minute candle.

## A tour of the dashboard

Every card has its own page under [The dashboard](cards/index.md). In order:

1. [Top bar](cards/top-bar.md): how fresh the data is; the Strategies and Data feeds buttons.
2. [Currency strength](cards/currency-strength.md): which currencies are strong or weak on each timeframe.
3. [Signals](cards/signals.md): what your live strategies found; click one for its [pop-up](cards/signal-popup.md).
4. [Chart](cards/chart.md) and [Correlations](cards/correlations.md).

## Your first strategy

Open **Strategies**, click **+ New strategy**, add a trigger in the [condition editor](cards/condition-editor.md)
(for example *RSI(14) crosses below 30*), set the exits, **Save** and tick **Run live**. See
[Strategies](cards/strategies.md) for every option.

## How much history

The board downloads 15-minute candles and builds every other timeframe from them. Two settings in `settings.toml`
(under `[data]`) decide how much it keeps and how much the live board shows:

| Setting | Example | What it does |
|---|---|---|
| `history_days` | `1826` (5 years) | how much history to keep. Raise it and the board downloads the older candles on its next refresh |
| `board_days` | `365` | how much of that the live board loads (strength, signals, charts), so it stays quick |

The backtest add-on uses all of the history kept; the live board only the last `board_days`.

!!! tip "More history, fairer tests"
    Backtests and the strategy finder are much more trustworthy with several years of candles: more trades, and room
    for [walk-forward](guides/finding-strategies.md#walk-forward-does-picking-on-the-past-pay-later) checks.
