# News, positioning and economic data as filters

!!! plain "In plain words"
    **What it is:** besides price, a strategy can check things from outside the chart: the news mood, how other
    traders are positioned, interest rates, economic surprises, attention, and (for shares) earnings and analysts'
    forecasts.

    **Where it comes from:** the companion app **Market Mood Board**, which collects it all and stamps each item with
    the time it arrived. MarketStrategyBoard asks it for the data when it scans.

    **The rule that keeps it honest:** every value is used only from the moment it was actually available, never
    from the date it's about.

## What's available

| Group | Filters | A typical rule |
|---|---|---|
| News | `NewsMood`, `NewsVolume`, `NewsClusters`, `RiskMood`, `Event` | `NewsMood above 0.1`: buy only when the news favours the pair |
| Attention and market stress | `Attention`, `MacroRisk` | `Attention.trends below 2`: stay out when everyone's suddenly searching for it |
| Positioning | `COT`, `Retail`, `Crowd`, `ShortChange`, `ShortDays` | `Retail.positions below -20`: buy when over 70% of retail traders are short (contrarian) |
| Rates and the economy | `RateDiff`, `YieldDiff`, `YieldCurve`, `RateDecision`, `SinceDecision`, `DataSurprise`, `SinceData`, `LeadingDiff`, `Commodity` | `RateDiff above 0`: buy only pairs where the base currency pays more interest |
| Shares | `Earnings`, `SinceEarnings`, `Revisions`, `RelStrength` | `RelStrength(60) above 0`: buy shares beating their market over ~3 months |

Each one, with its exact meaning and settings, is in [every indicator, pattern and filter](../reference/indicators.md#news-and-attention-from-market-mood-board).

## When is a value "known"?

| Data | Counts from |
|---|---|
| A headline | the time Market Mood Board first read it (news found later for past dates: its published time) |
| An economic release | its release time; the first published figure, not a later revision |
| COT positions | the Friday it's published (the positions are from the Tuesday before) |
| Short interest | about two weeks after its settlement date, when it's published |
| A company's results | 22:00 UTC on the report day |
| A filter on another timeframe | the last candle of that timeframe that had closed |

## When there's no data

A news or positioning filter with **no value** (Market Mood Board isn't running, or the date is before its history
starts) is **skipped**, not failed: the signal still appears, and its pop-up says **ignored: no news**. Otherwise
switching Market Mood Board off would silently block every signal of every news strategy.

The filters skipped like this are `NewsMood`, `NewsClusters`, `NewsVolume`, `RiskMood`, `Event`, `COT`, `Retail`,
`Crowd`, `RateDiff` and `Commodity`.

!!! warning "The newer outside-data filters block instead (December 2026)"
    `Attention`, `MacroRisk`, `YieldCurve`, `YieldDiff`, `LeadingDiff`, `RateDecision`, `SinceDecision`,
    `DataSurprise`, `SinceData`, `Earnings`, `SinceEarnings`, `Revisions`, `ShortChange`, `ShortDays` and
    `RelStrength` currently **block** a signal when they have no value, even though their descriptions say
    "ignored". Until that's changed, use them only where their data exists (for example, the share filters only in
    share strategies), and compare backtests only over the dates their data covers.

Two things follow:

- **Backtests on older history behave as if the filter weren't there**, for the dates with no data. Compare results
  only over the period the data covers.
- **Currency-only data stays empty for other instruments.** An index or a share has no base and quote currency, so
  filters like currency strength, `NewsMood` or `COT` have no value there rather than a guessed one.

!!! tip "How far back does it go?"
    It varies a lot. Interest rates, COT and most economic series go back many years. News headlines only go back as
    far as Market Mood Board has been collecting, plus what it could find for past dates, which is far less. Check a
    feed's history in [Data feeds](../cards/data-feeds.md) before trusting a backtest that uses it.

## Good to know

- **Direction:** like every rule, you write these for buys and the board mirrors them for sells. `NewsMood above
  0.1` becomes "below -0.1" for sells. Filters with no direction (`NewsVolume`, `Attention`, `SinceDecision`...) stay
  the same for both.
- **With the crowd or against it:** many of these can be read either way (`Retail.positions below -20` is
  contrarian; `above 20` follows the crowd). Decide which you mean before testing, not after seeing the results.
- **More data isn't more edge.** Slow data (rates, macro) can look important in a backtest simply because markets
  were in different moods in different years. Check results on newer data the strategy never saw.
