# Currencies, indices, metals, oil and shares

!!! plain "In plain words"
    **What it is:** the board watches the 28 currency pairs made from the 8 major currencies, and can also watch stock
    indices, gold, silver, oil and individual shares.

    **What's different about each:** pairs, indices, metals and oil have 15-minute candles, so every timeframe from 15m
    to weekly. Shares have daily candles only, so they get daily and weekly signals.

    **Why it matters for filters:** currency data (strength, news mood, COT, interest rates) only applies to things
    priced as one currency against another. Everything else gets the filters that make sense for it.

## What can be watched

| Kind | Instruments | Timeframes | Prices from |
|---|---|---|---|
| Currency pairs | all 28 pairs of USD, EUR, GBP, JPY, CHF, AUD, CAD, NZD | 15m, 1h, 4h, D, W | your data source (OANDA), with real bid and ask |
| Stock indices | S&P 500, Nasdaq 100, Dow 30, FTSE 100, DAX 40, Nikkei 225, ASX 200 | 15m to W | OANDA |
| Metals | gold, silver | 15m to W | OANDA |
| Oil | Brent, WTI | 15m to W | OANDA |
| Shares | the shares Market Mood Board follows | D, W | daily candles collected by Market Mood Board |

## Choosing them

In `settings.toml`, under `[data]`:

```toml
instruments = ["SPX500", "XAUUSD"]   # just these, besides the 28 pairs
instruments = []                     # currency pairs only
```

Leave the line out to watch all of them. Shares appear by themselves once Market Mood Board has their daily
candles; which shares it follows is set in Market Mood Board.

## Price steps and sizing

| Kind | One step | Notes |
|---|---|---|
| Currency pairs | a **pip**: 0.0001 (0.01 for pairs with JPY) | one lot = 100,000 units of the base currency |
| Indices | 1 point | one unit of a CFD: one point = 1 of the index's currency (e.g. $1 for the S&P 500) |
| Gold / silver | 0.1 / 0.01 | |
| Oil | 0.01 | |
| Shares | 1p (London) or 1c (US) | prices are in pence or cents |

The signal pop-up's **plan** works out a position size from the settings under `[risk]` (balance, account currency,
% to risk), converting the stop distance into your account currency.

## Which filters apply

| Filter | Pairs | Indices, metals, oil | Shares |
|---|---|---|---|
| Price indicators and patterns | ✓ | ✓ | ✓ |
| Currency strength, `NewsMood`, `COT`, `RateDiff`, `Retail` | ✓ | empty | empty |
| Market-wide risk (`RiskMood`, `MacroRisk`), the calendar, rate decisions | ✓ | ✓ | ✓ |
| `Earnings`, `Revisions`, `RelStrength`, short interest, `Crowd` | | | ✓ |

**Empty** means the filter has no value there and is skipped (the pop-up says so), never guessed. An index has no
"base" and "quote" currency, and good US news can lift or sink the S&P 500 depending on what the news is.

## Good to know

- **When a share's day ends:** London shares at midnight London time; US shares at 05:00 London time the next morning
  (the data includes overnight trading). The board only uses finished days, so the newest daily candle is never
  half-formed.
- **Spreads differ a lot.** Index and metal spreads are wider than major currency pairs in pips but small next to
  their usual moves; share spreads come from the broker's live quotes where known. Backtests always charge them.
- **Weekends and holidays:** currency markets close from Friday evening to Sunday evening (UTC); indices, shares and
  oil follow their exchanges' hours. No new candles means no new signals.
