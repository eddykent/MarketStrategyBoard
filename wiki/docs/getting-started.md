# Getting started

!!! note "To write"
    Install, first run, connecting a data source, the dashboard tour (signals, charts, strategies, feeds), and
    your first strategy. Screenshots go in `docs/images/`.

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
