# MarketStrategyBoard

Build trading strategies from indicators, chart patterns and outside data, watch the signals they create, and
(with the backtest add-on) test them and let the strategy finder search for new ones.

<div class="glance" markdown>
**Strategies create signals.** A strategy runs in the background (indicators, filters, currency strength,
patterns, news) and creates a **signal** when its trigger fires and every filter agrees. Track records and
backtests judge strategies, never single signals.
</div>

```mermaid
flowchart LR
  A[Candles<br/>28 FX pairs] --> B[Indicators<br/>and patterns]
  N[News, calendar, COT,<br/>crowd positioning] --> C
  B --> C{Strategy:<br/>trigger + filters}
  C -- all agree --> D[Signal<br/>blue buy / red sell]
  D --> E[Signal log<br/>and charts]
  E --> F[Track record<br/>and backtests]
```

## Where to start

- **New here?** [Getting started](getting-started.md), then the [glossary](reference/glossary.md) for any word you don't know.
- **What can I use in a rule?** [Every indicator, pattern and filter](reference/indicators.md), explained.
- **Is my strategy any good?** [Reading the track record](guides/track-record.md).
- **Something looks wrong?** [Problems and questions](faq.md).
- **Building strategies:** the guides to [patterns](guides/patterns.md), [news and economic data](guides/outside-data.md), [instruments](guides/instruments.md), [divergences and levels](guides/divergences-and-levels.md), [finding strategies and checking they're not luck](guides/finding-strategies.md), and [reading the charts](guides/charts.md).
- **Connecting your own tools:** the [API](api.md).

!!! note "This guide is growing"
    Pages are added as the board grows. Buys are shown in <span class="buy">blue</span> and sells in
    <span class="sell">red</span> everywhere, as on the board.
