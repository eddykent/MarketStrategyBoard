# MarketStrategyBoard — Design

A forex signal dashboard that shows a short list of promising signals and the reasons behind each one: the indicators, currency strength, patterns and news, so a trade is fully understood before it's placed.

Separate from AIR. AIR stays parked as the learning record; MarketStrategyBoard is a fresh codebase. Ideas from AIR (e.g. currency strength) are rewritten, not copied.

Original brainstorm: `idea.txt`.

## Terminology (Edward, 2026-11-23)

Keep these straight everywhere (code, UI, docs):
- **Strategy:** a recipe that runs in the background, combining indicators, filters, currency strength, chart patterns and (later) news. It is what gets judged: track records, coin-flip comparisons and backtests are about **strategies**.
- **Signal:** what a strategy *creates* when its conditions are met: one event on one pair, timeframe and candle, with its reasons. One row in the signal log.
- **Trigger:** the condition in a strategy that marks the moment (e.g. "RSI(14) crosses below 30"). The log's `signal` column holds the trigger's name.
- **Filter:** a condition in a strategy that must hold for the trigger to count (e.g. "4h RSI not above 70").
- **Indicator:** maths only (RSI, EMA, ATR...). Used by triggers and filters; never judged on its own.
- **Exit signal:** a condition that closes an open trade early, before its stop or target (e.g. "RSI(14) crosses
  above 70"). It is just a trigger firing the other way (Edward, 2026-11-25), so the finder tries every trigger,
  reversed, as an exit signal. Stored as `exits.when`.

The six v0.1 rules together are the built-in strategy **`core`**.

---

## Goals

1. **For me first.** A tool I actually open every day.
2. **Sellable later.** Designed from day one so it can be packaged (Gumroad) and, if demand shows, hosted (subscription).
3. **Portfolio piece.** "Python numeric engine + React UI, shipped as a product."

## Non-goals (for now)

- Placing trades automatically. MarketStrategyBoard informs, the trader decides.
- Markets beyond the 8 major currencies.

---

## Scope

**Currencies:** USD, GBP, EUR, JPY, AUD, CAD, CHF, NZD, making **28 pairs**.

**Timeframes:** 15m, 1h, 4h, D, W. The **smallest timeframe is configurable** (15m default; 10m/5m possible later).

Why 15m rather than 10m: it's a standard timeframe on most trading platforms (MT4/MT5 have no 10m), so signals match the charts users already look at. It also gives more time to read a signal's reasons before the next candle, and every provider serves it directly. Scan speed was not a factor, since either takes seconds.

**Refresh (only while the app is open):**
1. On open: download the candles missing since the last stored one for each pair, then run a full scan straight away.
2. While open: re-scan just after each candle of the smallest timeframe closes. Target: well under a minute end to end.
3. On close: nothing keeps running in the background.

**Data approach:** fetch the provider's smallest candle size and build every other timeframe from it. This makes all providers behave the same, even ones without 10m candles.

---

## Architecture

```
┌──────────────┐     ┌───────────────────────────────┐     ┌──────────────┐
│ Data adapter │ ──▶ │  Engine (Python, numpy)       │ ──▶ │  API         │ ──▶  React UI
│ OANDA / 12D  │     │  resample → indicators →      │     │  (FastAPI)   │
│ / CSV ...    │     │  strength → patterns → signals│     └──────────────┘
└──────────────┘     └───────────────────────────────┘
```

- **Data adapters** (one interface, many providers): OANDA (default, free practice account), Twelve Data, Alpha Vantage, local CSV for testing/demos.
- **Engine:** pure functions over numpy arrays. No web or DB code inside, so it's testable and reusable.
  - **Core principle: every indicator, trigger and filter runs over a whole price history at once**, returning a value per candle. The live scan reads the last value; a backtest runs the same code over years. One codebase covers both.
  - **Never use future candles:** a value at candle *t* may only use data up to *t*. Tests enforce this, e.g. truncating the history must not change past values.
- **API:** FastAPI serving signals, strength and chart data as JSON.
- **UI:** React. Strength heatmap, signal list, chart with indicator overlays and filter zones.
- **Storage: the data is a cache, not a database.** Every candle can be downloaded again, so:
  - One Parquet file per pair (e.g. `EURUSD.parquet`), storing only the base-timeframe candles. All other timeframes are built in memory.
  - Small: about 25k rows per pair per year at 15m, a few MB for all 28 pairs.
  - Kept in the per-user app folder (`%LOCALAPPDATA%\MarketStrategyBoard` on Windows, via `platformdirs`), and the location can be changed.
  - A missing or corrupt file is simply downloaded again.
  - No database server to install, so it can ship on Gumroad.

---

## Signals (v0.1, built 2026-11-22)

- **Signals are events, not states:** "RSI crossed below 30 on this candle", so each one fires once.
- **Only completed candles** can trigger signals; a forming 4h/D/W bar has no real close yet.
- **v0.1 triggers** (together, the built-in strategy `core`): RSI oversold/overbought (reversal), MACD crosses (momentum), Bollinger band breaks (reversal). ATR is attached to every signal (in pips) as a guide to stop size.
- **Judged against currency strength** (gap = base strength minus quote strength), on the signal's own timeframe and the next one up (using only higher-timeframe bars that had already closed):
  - *Momentum:* "trend agrees" (both timeframes), "mixed", or "against trend".
  - *Reversal:* these only fire after a move against them, so own-timeframe strength is always against them. They're judged on the higher timeframe: "pullback in trend" if it agrees, "counter-trend" if not. (The original notes predicted this: "the signal might focus on contrarian things".)
- **Aroon indicator: written by the user (2026-11-22)**, test-first, in `indicators.py` (`rolling().apply` with a flipped window so ties go to the newest candle). Not yet used by a trigger: wiring it in is still to do.
- **Still to come:** Aroon as a trigger, conflicting signals on the same candle shown together, and per-method strength thresholds.

## Context filters (proposed 2026-11-22, user's idea)

Rules that check the **same pair on another timeframe** when a signal fires, using only higher-timeframe candles that had already closed (the same as-of logic as `gap_htf`). Examples:

| Rule | Meaning |
|---|---|
| Daily RSI agrees | buys only if daily RSI > 50; sells only if < 50 |
| 4h RSI not stretched | skip buys if 4h RSI > 70; skip sells if < 30 |
| Above the trend line | buys only if price > 200 EMA on the next timeframe up |
| Enough movement | skip if ATR is in its lowest 20% for that pair |

- **Mirrored:** one rule covers both directions ("agrees with direction").
- **Timeframe:** relative ("same", "next up", "two up") or fixed ("D").
- **Engine:** each rule adds a context column to `scan` output plus a pass/fail; the API takes a filter set; the UI gets an "Add filter" panel and shows each rule's value in the signal's reasons.
- **A saved filter set is a strategy.** This is the first piece of the v0.5 strategy designer, and what the backtesting add-on would test.

**Decided 2026-11-22:**
- **Timing:** later, not next. Keep v0.2 (charts + track record) first.
- **Customisable from the signals table:** filters are added, edited and toggled in the signals table UI (e.g. an "Add filter" control above the table, with each active filter shown as a removable chip), not hard-coded in the engine.
- **Filters have pluggable sources, not just indicators.** One shared interface ("given a signal, return a value + pass/fail + a reason"), with sources added over time:
  - *Technical* (first): indicator values on other timeframes, as above.
  - *Currency strength* (already exists as `gap` / `gap_htf`, to be moved under the same interface).
  - *News* (with v0.4): e.g. "no high-impact event for either currency in the next N hours", "central bank tone agrees with direction". Each news filter must cite the article/event in the signal's reasons.
- The engine side must keep the no-look-ahead rule for every source. For news, that means only items published before the signal's candle closed (this matters for backtests).
- **Timing changed 2026-11-23:** pulled forward to come next (see the next section). Every week the log runs with only the built-in rules is a week without evidence for the strategies Edward actually wants to test.

## Indicators, conditions and strategies (decided 2026-11-23)

Edward's idea: lots of indicators, with strategies built from **several** indicators, not one. Some indicators act as **filters**, often on a higher timeframe (e.g. "don't buy if 4h RSI > 70").

**1. Indicators only compute.** Each takes candles + parameters and returns named output series (e.g. `RSI(14) → value`; `MACD → line, signal, hist`; `Bollinger → lower, mid, upper`). They're registered with metadata: name, default parameters, outputs, whether they're bounded (0–100). Adding an indicator = the maths + one registry entry. Vectorised across instruments like everything else.

**2. Conditions are one shared vocabulary**, the same for every indicator:
- `above` / `below` a level or another output (`RSI < 70`, `close > EMA(200)`)
- `crosses_above` / `crosses_below`
- `rising` / `falling` over N bars
- `between` (2026-11-25, Kept #53): `RSI(14) between 40 and 60`, both bounds included, either bound a number or
  a series (`close between Bollinger.lower and Bollinger.mid`). Mirrors by reflecting the band and swapping the
  bounds (`RSI between 30 and 45` -> `between 55 and 70`; paired indicators swap the output instead; neutral
  stays). The finder's Tune steps each bound on its own and never lets them cross. The condition dialog has
  "is between" with two numbers; series bounds are typed.
- later: percentile ("ATR in its lowest 20%")

**3. Trigger vs filter is a role, not a kind of indicator.** The same condition can be either:
- **Trigger:** the moment a condition becomes true (the event; fires once). The log's `signal` column holds the trigger's name, and stays as it is.
- **Filter:** whether a condition holds at that moment, on any timeframe (`same`, `next up`, `two up`, or fixed like `D`), using only higher-timeframe bars that had already closed (the same as-of logic as `gap_htf`).
- **Mirrored:** one rule covers both directions; "don't buy if RSI > 70" also means "don't sell if RSI < 30".
- Currency strength becomes just another filter under the same interface.

**4. A strategy is a saved recipe (JSON)** that runs in the background: one trigger plus any number of filters, with an id (the log's `strategy` field). Each time its trigger fires and every filter passes, it **creates a signal**. Example:
```
trigger:  RSI(14) crosses below 30            [same tf]   → buy idea
filters:  RSI(14) not above 70                [next up]
          close > EMA(200)                    [D]
          ADX(14) > 20                        [same]
          currency strength agrees            [next up]
```
Each part goes into the created signal's `components` list with its value and pass/fail.
- **One or more triggers + filters (changed 2026-11-23):** any trigger can create a signal; every filter must pass. `core` needs this (three trigger ideas). "Trigger B within N bars of trigger A" can come later.

**5. Proof it works:** rewrite today's six built-in rules as a strategy file `core`, and test that it produces exactly the same signals as the current `detect()`. Then swap the engine underneath without breaking anything.

**Added 2026-11-23:** ADX (+DI/-DI), Williams %R, Stochastic RSI, Rate of Change, Donchian, Keltner, Parabolic SAR, Supertrend and Ichimoku (without the lagging span, which would look ahead), on top of SMA, EMA, RSI, MACD, Bollinger, Stochastic, Aroon, CCI and ATR. PSAR and Supertrend are recursive, so they loop per instrument.

**Indicators to add (original list):** SMA and EMA (Edward, test-first), ADX/DMI, CCI, Williams %R, Stochastic RSI, Rate of Change, Donchian channels, Keltner channels, Parabolic SAR, Supertrend, Ichimoku. Register the existing Aroon and Stochastic.
- **No volume indicators for now:** FX "volume" is only a tick count. Add them if/when the app is adapted for stocks.

**Built 2026-11-23:** SMA/EMA (Edward); `engine/registry.py` (8 indicators, references like `MACD(12,26,9).hist` and `EMA(200)[1]`, an `Evaluator` that computes each indicator once, on one pair or a whole panel); `engine/conditions.py` (the six ops, parse/print/JSON, `mirrored()`, `monotone`). Tests prove the conditions reproduce `detect()`'s six rules exactly, and that its sell rules are the mirrors of its buy rules.
- **Mirroring depends on the indicator's kind:** *oscillator* (flip the op, reflect the level around the centre: RSI below 30 → above 70), *price* (flip the op, swap lower↔upper and high↔low), *paired* (keep the op, swap outputs: Aroon up above 70 → Aroon down above 70), *neutral* (ATR, ADX: no direction, mirror = itself). A fixed price level (`close above 1.1`) can't be mirrored.
- **Monotone (can't repaint):** `high above/crosses_above X` or `low below/crosses_below X`, where X is a number or a previous candle's value (`[1]`). Conservative: False means "not proven".

**Strategies built 2026-11-23** (`engine/strategy.py`, `strategies/core.json`):
- A strategy file has `id`, `name`, `description`, `triggers` (name, `when`, side, style, optional `detail` template with `{value}`/`{right}`, `mirror_name`/`mirror_detail`), `filters` (`when`, `timeframe`: `same`/`next`/`next2`/fixed like `D`, `mirror`), and optional `timeframes` to run on.
- Bad files are rejected when loaded (unknown indicator, missing mirror name, a fixed price level that can't be mirrored, unknown timeframe).
- A filter on a timeframe that doesn't exist (e.g. `next` above W) blocks the signal rather than being skipped.
- **`core.json` reproduces `detect()` exactly:** all 155,833 signals in a year of real data (28 pairs × 5 timeframes) match on time, name, direction, style, detail, close and ATR. `scan` now runs strategies (default: `core`), and its output and the log carry each signal's `strategy`. `detect()` stays only as a test reference, to be deleted once trusted.
- **Components now record conditions:** `{"kind": "trigger", name, condition, timeframe, left, right}` and `{"kind": "filter", condition, timeframe, left, right, passed}`, where left/right are the two values compared. (Rows logged before this used `kind: indicator`; their `code_version` tells them apart.)
- Speed: the live scan with `core` takes about 3.5 s; a full-year scan of `core` + a filtered strategy about 7 s.
- **Still to do here:** move currency strength under the same filter interface (its components still use `name/value`); load user strategies from the settings folder and log them live; vectorise across pairs.

**Build order:** ~~SMA/EMA → registry + conditions → `core` as a strategy (identical output) → filters on other timeframes~~ → more indicators → strategy files in the log → UI ("Add filter" chips) later.

## Signal log and track record (decided 2026-11-22)

**Why:** live signals are shown even though no edge is proven yet (it's an analysis tool, so the wording states facts like "RSI crossed below 30", not claims like "BUY"). A log written at the time is evidence; a regenerated history is only a backtest, and lets overfitting creep in (tweak the rules, regenerate, it looks better). AIR's strategy finder showed this: +1,199 on design data, -518 on test.

**Core (free) writes the log.** It records whether or not the add-on is installed, so a buyer doesn't start with an empty history.
- **SQLite** (`sqlite3`, standard library): safe to append while the server runs, easy to query, and a unique key stops rescans writing duplicates. Not CSV (no unique key), not Parquet (poor at small appends; it stays for candles).
- **Unique key:** strategy, pair, timeframe, candle time, signal (the trigger's name).
- **Fields:** pair, timeframe, candle time, signal, direction, style, verdict, detail, ATR, **first seen** (wall-clock time the scan found it), **bid/ask at that moment**, **code version** (git commit hash, so you can always tell which rules produced a signal), and **source** (`live` or `backfill`).
- **Records only while MarketStrategyBoard is running.** Gaps are expected.
- **Built 2026-11-23** (`marketstrategyboard/signallog.py`). Also logged per row (Edward's idea, 2026-11-23):
  - **`strategy`**: which strategy created it. `"core"` = the built-in `detect()` rules; saved strategies get their own ids later. Part of the unique key, so two strategies can each create a signal on the same candle.
  - **`detail`**: one human sentence ("RSI(14) fell below 30 to 28.1").
  - **`components`**: a structured JSON list of everything that produced the signal: `{"kind": "indicator", name, params, value, rule}` and `{"kind": "filter", name, method, timeframe, value, passed}`; chart patterns will add `{"kind": "pattern", ...}`. A new kind never needs a schema change, and SQLite's `json_each()` can query inside it (e.g. "every signal whose 1h strength filter passed").
  - The file carries a schema version (`PRAGMA user_version`); a newer file is refused rather than misread.
- **Live means seen promptly:** a signal is only logged as `live` if its candle closed within **30 minutes** (two base candles) of being seen. Otherwise, e.g. Friday's daily candle first seen on Monday, the log would pair an old signal with Monday's price. Those are left for backfill. Pairs whose download failed are skipped too.
- **Bid/ask** come from OANDA's newest 5-second `BA` candle (no account ID needed), fetched only for pairs with a new signal.
- View it with `python -m marketstrategyboard log [PAIR]` or `GET /api/log`.

**Backfill and reproducibility.** `detect()` only uses completed candles and never looks ahead (tested), so past signals can be regenerated exactly from candles **for a given code version**. The backtest uses this to fill gaps, but backfilled rows are labelled `source = backfill` and never mixed into the live record. What a backfill can't recover:
- the exact moment it would have been seen (it uses candle close + the usual refresh delay instead)
- the live bid/ask. The OANDA adapter currently downloads mid candles only (`price: "M"`); OANDA can also serve bid and ask candles (`"MBA"`), which would give a realistic spread at the candle close.

**Add-on (paid) reads the log and shows each strategy's track record:**
- hit rate per strategy, broken down by trigger / pair / timeframe / verdict (e.g. +1×ATR before -1×ATR), **after spread**
- **compared with a random-entry baseline** on the same pair and timeframe ("strategy vs coin flip")
- **sample size and uncertainty**, or "too few cases to judge"
- the live forward record and the regenerated backtest side by side, clearly labelled as different things
- Bad results are shown, not hidden: learning that a strategy doesn't beat a coin flip is worth paying for.

**Free teaser:** the core shows how many signals a strategy has created ("38 signals on this pair"), with accuracy locked.

**First question it answers:** within `core`, do "trend agrees" signals beat "against trend" ones? If not, the strength-judging idea needs rethinking.

**Track record engine: built 2026-11-23** (private add-on, `marketstrategyboard_backtest/track_record.py` + `service.py`):
- **The measure:** enter at the signal candle's close (buy at the ask, sell at the bid). WIN = +1 ATR before -1 ATR within 50 candles of the signal's timeframe, at the price you'd exit at; a candle touching both = LOSS (assume the worst); EXPIRED if neither; OPEN if there aren't enough candles yet. Vectorised with a sliding window over each signal's next 50 candles.
- **Spreads:** the median **logged live** spread per pair once the log has 5+ quotes for it, otherwise an assumed one on the generous side (1.5 pips majors, 3 pips crosses). The result says which was used.
- **Rows:** strategy (backtest, with filters), trigger alone (backtest, no filters), live (from the log, entered at the logged bid/ask), and the **coin flip** (the same test from every candle, for the same mix of pairs, timeframes and directions).
- **Statistics:** 95% Wilson range on each win rate; under 30 decided trades = "too few to judge". The verdict says two things: versus the coin flip ("beats" only if the whole range is above it) **and** whether it makes money after spread (with a 1:1 target/stop that needs over 50%), in R per trade. Beating a coin flip isn't the same as profit.
- **Caching:** the first request for a strategy scans its whole history (about 9 s for `core`); everything after reuses it until the next refresh.
- **First findings on a year of real data (sobering, and the point of the product):** `core` overall won 30% of 155,859 trades vs a coin flip's 29%: better than random, but still about -0.4R per trade after spread. Double tops/bottoms: 28% vs 29%. **Spread is the main reason the coin flip sits well under 50%:** on 15m, where 1 ATR can be 5-10 pips, a 2-3 pip spread moves the target further away and the stop closer. Worth showing users plainly, and a reason to favour higher timeframes or wider targets.
- **Next for it:** a "partial candle exit check" for same-candle hits; target/stop multiples as settings; per-quality-metric breakdowns for patterns; bigger history.

**Uses each strategy's own exits (2026-11-23, Edward's request):**
- Stop and target come from the strategy's `exits`, placed from the signal candle's close exactly as the trade plan shows them. Filled at the ask/bid (or the bid/ask logged live) and exited at the price you'd get, so the spread makes the stop a little further and the target a little nearer.
- **Results in R:** a win = reward / risk measured from the actual fill; a loss = -1R. "Makes money" is judged on the **average R and its 95% range**, not the win rate (a 2R target can make money winning 40%). Exits on the wrong side of the fill count as *invalid*, not as trades.
- **The coin flip uses the same exit rules** from every candle (ATR, pips, indicator or reward multiple), so the comparison is like for like.
- On a year of real data, `core` (1 ATR each way): 39% won vs 38% for the coin flip, still -0.33R per trade after spread. (Before this change the target was measured from the spread-inflated fill, charging the spread twice: 30%.)

**Full history stays available for the paid side (Edward, 2026-11-23):** the 2,500-candle window applies ONLY to the free app's live scan. Track records, full backtests (v0.6) and the **strategy finder (paid add-on)** scan the whole history; the free engine exposes that through `scan(recent_bars=None)`.

**Two accuracies (Edward, 2026-11-23), both in the paid add-on:**
- **Trigger accuracy:** each trigger condition measured on its own, with no filters (e.g. every time `RSI(14) crosses_below 30` happened). A fact about the indicator, shared by every strategy that uses it.
- **Strategy accuracy:** the same measure on the signals a strategy actually created, i.e. after its filters, from its signals backtested (and from the live log as it grows).
- Shown side by side, the gap answers **"do my filters earn their keep?"**: if the strategy doesn't beat its own trigger alone, the filters are just throwing signals away. Edward: "a good useful metric that is worth paying for".

### Repainting and mid-candle signals (discussed 2026-11-23)

- **Repainting:** a trigger checked on the unfinished (live) candle can fire and then disappear before the candle closes. A backfill only ever sees closed candles, so it never sees these "ghost" signals, and backfilled records look better than live ones.
- **Idea (liked, not built yet):** log signals mid-candle, and record it when a signal disappears. The repaint rate per trigger (and so per strategy) is then something we can measure and show.
- **Monotone triggers can't repaint.** Within a candle, the high can only rise and the low can only fall. A condition that only gets truer as the high rises or the low falls, and never uses the close, stays fired once it fires. Example: "high > highest high of the previous 20 bars".
- **Triggers that can repaint:** anything that uses the close (RSI, MA crosses, engulfing, close above a level); conditions that need something *not* to happen (e.g. "Aroon Up > 70 and Aroon Down < 30", where a new low later in the candle sends Aroon Down to 100); and crossovers that mix both sides.
- **Plan:** tag each condition `monotone: true/false` in code. Monotone triggers should show a 0% repaint rate, so any repaint from one is a bug (or the data feed revising a high or low). That makes the repaint rate a test as well as a feature.
- Note: this changes the current rule that `detect()` only uses completed candles. The live, mid-candle check must be kept separate from the closed-candle results that backfills reproduce.

### Backtest fill rules (decided 2026-11-23)

A backtest knows a signal fired *in* a candle, but not *when*. Only the live log has the real first-seen time and bid/ask.
- **Entry, signals from monotone level triggers:** the price is known even though the time isn't, because it fires at the level. Long: `entry = max(open, level)` (the open covers a gap through the level); short: `entry = min(open, level)`. Then add the spread (buy at the ask, sell at the bid).
- **Entry, signals from other triggers:** at the close of the signal candle (or the next candle's open).
- **Exits in one candle: assume the worst (current rule).** If one candle touches both the stop loss and the take profit, count it as a stop.
- **Backtest honesty check:** once the live log has a few weeks of entries, run the backtest over the same period and compare its assumed fills with what live actually saw. The gap shows how optimistic the backtest is. It could be a number shown in the paid add-on.

**Notes / later: partial candle exit check.** Replace "assume the worst" for ambiguous candles by looking at lower-timeframe bars inside the candle (e.g. 1m inside 15m) to see which of the stop or target was hit first. Only fetch them for the ambiguous candles, which keeps it cheap. Dukascopy offers free FX data down to tick level (check its terms first).

## Vectorised, instrument-agnostic engine (decided 2026-11-22)

The engine should run every indicator, condition and pattern over **all instruments at once** (a time × instrument panel, like AIR's pairs × bars × channels cube), not loop over them. This makes it faster and keeps one code shape everywhere, and it means the engine can be ported to **stocks, indices, crypto, etc.** later.
- Indicators already work on panels. `detect()` still loops per pair (`board.py`), so it's the first thing to change.
- `scripts/bench_indicators.py`: a panel is about 6× faster at 1.3k bars and about 1.1× at 25k bars. The gain is biggest for the live scan (short, repeated calls).
- **Trap:** `panel()` forward-fills gaps, which can create or hide crosses. Signals need a panel that leaves gaps as NaN, plus a test proving the panel version equals the per-instrument version.
- **Keep FX-specific parts at the edges:** currency strength, `pip_size` and pair names belong in an FX layer. The core talks about *instruments*, *tick size* and *sessions*, so stocks (overnight gaps, market hours, volume) can plug in later.
- Measure everything in **ATR units** (pattern height, line distances, breakout size), so results compare across instruments and asset classes.

## Divergences and bounces / breakouts (Kept #51, #52; built 2026-11-25)

**Divergences** (`engine/divergence.py`): RSIDiv, MACDDiv (MACD line), MACDHistDiv (histogram) are the base set; any
oscillator is one registry line away (`divergence(high, low, osc, order, max_gap)`). Outputs, all events (1 on the
candle): `bull` (price lower low, oscillator higher low), `bear`, `hidden_bull` (price higher low, oscillator lower
low: uptrend continuation), `hidden_bear`. Swings are confirmed pivots, so an event fires `order` candles after the
second swing, never before; the oscillator's value at a swing is its extreme within `order // 2` candles (MACD lags);
swings more than `max_gap` candles apart aren't compared. Pair with a zone filter for the classic reading
('RSIDiv.bull above 0' + 'RSI below 40').

**Bounces and breakouts** (`engine/levelplay.py`): SRPlay (SR zones), PivotPlay (daily floor pivots), PivotPlayW
(weekly). Each candle is judged against the levels as they stood BEFORE it (support = highest level at or below the
previous close, resistance = lowest at or above it). Events: `bounce` (touch within `touch` ATR, closes back as an
up candle), `break` (closes more than `margin` ATR through), `retest` (after a break, the first return to the
broken level within `within` candles that holds; a close back through cancels it), `fakeout` (pierces more than
`margin` ATR, closes back). Bull/bear each, mirrored by flipping the price.
- **Bug found on the way:** SR.support / SR.resistance are picked against the candle's OWN close, so
  'close crosses_above SR.resistance' could never fire (the old resistance has swapped sides by the close). The
  finder's SR rule now uses `SR.support[1]`, and the registry text says so.
- Tests: no look-ahead (a shorter history gives identical earlier values), upside-down prices swap every bull and
  bear output exactly, panels work. In the finder: 18 new triggers (regular divergences, bounces, fakeouts styled
  "reversal"; hidden divergences, breaks, retests "momentum"); SRPlay is heavy (S/R zones).
- **First census** (`scripts/events_census.py`, 28 pairs, 1h and 4h, next 10 candles in ATR, no costs): divergences
  fire about 13-23 per 1,000 candles per kind; level events are common (8-27% of candles: levels are dense and a
  0.1 ATR break is small). No event has a clear edge by itself (|t| <= 2.2 across ~70 tries, overlapping windows):
  building blocks for the finder, not strategies.
- **Same evening, Edward's "do those":**
  - **Divergence lines on charts**: a new Indicator field `overlay` (same call and drawing format as `draw`, but
    NOT a chart pattern: keeps the normal condition builder and isn't "heavy" for the finder). A line joins the
    two swings on price (blue bull, red bear, "Hidden ..." in the name), the oscillator's two values in the hover,
    and the oscillator's own panel is added to the chart. A signal's chart keeps a divergence that was held on by
    `keep` (it can be up to keep - 1 candles older than the signal). Legend: "Bullish / Bearish divergences".
  - **StochDiv** (Stochastic %K) and **CCIDiv** join the base set (same four kinds, same `keep`), in the finder as
    triggers and "in the last 10 candles" filters.
  - **Break margin default 0.1 -> 0.5 ATR** (`scripts/margin_study.py`, margins 0.1-1.0, 1h and 4h): at 0.1 breaks
    were 15% of 1h candles and fakeouts 14%; at 0.5 about 6% and 2%. No margin gave an edge by itself (|t| <= 2.2
    and inconsistent between 1h and 4h), so the choice is about meaningful, rarer events; Tune can still move it.

## Chart patterns and quality metrics (v0.3, ideas 2026-11-22)

**Priority (changed 2026-11-23):** the quality metrics **are part of v0.3**, shown in the free app. They describe the pattern itself and are interesting in their own right ("interesting to the user, and to me"). What stays paid is how well a *strategy* using them performs: accuracy, hit rate and backtest results.

**Built 2026-11-23: double tops and bottoms** (`engine/patterns.py`), after AIR's shape patterns:
- **Swing points** (vectorised rolling max/min): a swing high is the highest of the `order` (5) candles either side, and is only *known* `order` candles later. Consecutive swings of the same kind keep the more extreme one, so highs and lows alternate.
- **Shape:** high, low, high with the two highs within `tolerance` (0.5) ATR, the low at least `depth` (1.5) ATR below, 8-150 candles wide. Bottoms are the mirror image.
- **Fires on confirmation:** the first close through the neckline after the shape is known, within 40 candles, unless price makes a new extreme first. (Firing at the second peak is earlier but mostly catches tops that become new highs.)
- **Quality metrics (free, in ATR):** `height_atr`, `mismatch_atr` (peaks apart), `width`, `balance` (left/right symmetry), `break_atr` (how decisive the break was), plus the measured-move `target`.
- **In the vocabulary:** registered as `DoubleExtreme(order,tolerance,depth)` with outputs `bottom`/`top` (1 on the confirming candle), a *paired* kind, so `DoubleExtreme.bottom crosses_above 0.5` mirrors to `.top`. Registry entries can have a `draw` hook: patterns are drawn as shapes on the candles (peaks-trough line, dashed neckline, dotted target; bottoms blue, tops red, metrics on hover), not as a panel.
- **Built-in strategy `patterns`** (`strategies/patterns.json`) runs live alongside `core` and is logged. Live scan with both: about 5 s; a year of history: about 6 s (about 8,200 pattern signals across 28 pairs × 5 timeframes).
- Tests: hand-built price paths with known answers, failure cases, panels, and no look-ahead on random data.
- **To refine:** overlapping patterns (three near-equal peaks give two tops); which quality metrics predict follow-through (a job for the track record).

**Built 2026-11-23 (later): every other pattern family** (`engine/patterns.py`, one shared engine and drawing format):
- **Triple tops/bottoms** and **(inverse) head and shoulders**: five alternating swings; triples have three peaks within tolerance and a flat neckline through the lowest trough; H&S needs a head at least 0.5 ATR above two matching shoulders and a neckline through the two troughs (sloped). Both fire on a close through the neckline.
- **Harmonics** (Gartley, Bat, Butterfly, Crab, Deep Crab, Cypher) with **AIR's ratios** (± 0.05), tested vectorised on every run of five swings (order 3); they fire when D is confirmed. Target: 61.8% of AD.
- **Trend patterns** via the slope classifier: least-squares lines through the last five swings' highs and lows (they must fit within 0.6 ATR), classified by each line's rise over the width in ATR: converging = ascending/descending/symmetrical triangle or rising/falling wedge; parallel = rectangle or rising/falling channel; clearly widening = broadening formation. They fire on the first close outside either line, in that direction. Sanity check on real data: rising wedges mostly break down and falling wedges mostly break up, as the textbooks say.
- Each family member is a registry entry (`TripleExtreme`, `HeadShoulders`, `Gartley`... `RisingWedge`...) with outputs `bull`/`bear` (paired, so they mirror), a `draw` hook, and a trigger in the built-in `patterns` strategy (36 signal types). Searches are memoised per series so the family members share one run.
- **Performance (fixed 2026-11-23):** the live scan had gone from ~5 s to ~29 s. Now **~3-5 s**:
  - **Live window:** a live scan uses only the last `LIVE_HISTORY` = 2,500 candles per timeframe (plenty of warm-up: a 200-period EMA converges to ~1e-11; the widest pattern spans ~225 candles). A test runs the same live scan with and without the window and requires identical signals, levels and verdicts. Full-history work (track records, charts, backtests) still uses everything.
  - **Signals built only where needed:** `Strategy.run(since=...)` creates detail/components only for the recent candles in a live scan (it used to build the whole year's, ~200k objects, then throw them away).
  - **Trend patterns vectorised:** every window of swings is fitted with closed-form least squares and classified at once (was 180k `np.polyfit` calls): 4.5x faster. 99.7% identical to before; the 0.3% that differ sat exactly on a threshold.
  - **Conditions in numpy:** `Condition.evaluate` works on arrays, not pandas operations (it runs thousands of times per scan).
  - **Not vectorised across instruments on purpose:** one shared panel would put NaN rows where one pair has a missing candle, breaking crosses and rolling windows (see "Trap" under the vectorised engine). Indicators already accept panels; the per-pair loop is cheap now that the inner work is vectorised. PSAR and Supertrend are genuinely recursive (each value depends on the last), so they loop over time; within the live window that's cheap (numba could speed them up later if needed).
- **Matching pattern (AIR): left out for now.** It compares every stretch of price against templates across the whole history, which is very expensive; worth revisiting only if the track record shows the cheaper patterns have an edge.

**Grouped quality metrics built (2026-11-23):** `patterns.quality()` computes the groups in the table below for every family: *accuracy* (peak mismatch, swing-spacing evenness, harmonic ratio error in tolerance units, line fit), *clarity* (height, smallest swing, closes through the lines inside the pattern), *context* (move into the pattern and prior trend; the card adds the strength verdict and timeframe), *projection* (target, distance, stop beyond the pattern, reward:risk), *breakout* (break size, breakout candle vs ATR, how far towards a triangle/wedge apex) All use only data up to the confirming candle and are stored with each signal.
- **State dropped (Edward, 2026-11-23):** it looked after the signal. Instead, **forming patterns are to be logged when first seen** (a shape spotted but not yet confirmed), with the same `first_seen` timestamp and bid/ask as signals: as useful as knowing when a signal was first seen. Later, the log can show how long patterns take to confirm and how often a forming one never does.

**Pattern metrics on signals (2026-11-23, Edward):** a pattern signal's trigger component carries the pattern that fired (name, quality metrics, target), so the signal card shows them under *What happened* in plain words, and they're stored in the log for later (e.g. "do taller double tops work better?").

**Charts (2026-11-23, Edward's requests):** patterns are filled, thicker and labelled at the confirming candle; a signal's chart draws **every line of each indicator it uses**, with the ones its conditions use in bold and the rest faded; a signal's chart shows **only the pattern that created that signal** (`focus`), while the pair chart shows all of them. The pair chart has three groups of badges: **indicators**, **patterns** and **filter regions** (any condition on any timeframe, shaded teal where it holds; news regions later).

**Reuse from AIR:** harmonics (Butterfly, Gartley, Bat, Crab, Deep Crab, Cypher) and shapes (double/triple tops and bottoms, head and shoulders) are fine to port. **Trend patterns** (triangles, wedges, channels, rectangle) need rewriting. Everything runs vectorised across instruments.

**Possible trend-pattern rewrite:** one pipeline instead of 7 classes:
1. find pivots (vectorised swing highs/lows, with prominence measured in ATR)
2. fit a line through the recent pivot highs and another through the pivot lows
3. **classify by the two slopes** (in ATR per bar): converging with both sloping → symmetrical triangle; one flat → ascending/descending triangle; both the same way and converging → wedge; parallel → channel; both flat → rectangle.

**Every pattern found gets quality metrics,** so a good find can be compared with a bad one. They split into two groups:

*Measured when the pattern completes (free, no look-ahead):*
| Metric | Meaning | Examples |
|---|---|---|
| **Accuracy / fit** | how close it is to the ideal pattern | harmonics: each Fibonacci ratio's error against its ideal, in tolerance units; trend patterns: mean distance of touches from the lines (in ATR) and number of touches per line; shapes: how equal the peaks are (in ATR) and how evenly spaced in time |
| **Clarity** | how clearly it stands out from noise | pivot prominence vs ATR, closes that break the lines inside the pattern, pattern height in ATRs |
| **Context** | whether the surroundings suit it | prior trend (e.g. a wedge needs one), currency-strength verdict, timeframe |
| **Projection** | where it points, and risk/reward | measured-move target (pattern height projected from the breakout), harmonic targets (e.g. 0.382/0.618 of AD), stop beyond the pattern → **reward:risk** |
| **State** | where it is in its life | forming / complete / broken out / failed, and age in bars |

*Measured after it plays out:*
| Metric | Meaning |
|---|---|
| **Breakout strength** | close beyond the line in ATRs, breakout candle size vs ATR, and for triangles how far towards the apex it broke |
| **Reliability / hit rate (paid)** | target reached before stop, after spread, **compared with a random-entry baseline**, with sample size. Reported **by quality bucket** (e.g. top-third accuracy vs bottom third) |

- **The metrics stay whether or not they predict anything (Edward, 2026-11-23):** they're interesting to see in their own right. Storing them with every signal makes them queryable for data mining, so the add-on can test whether higher accuracy or clarity means a higher hit rate; any *combined* score must earn its place that way.
- **Show the separate metrics first, not one combined score.** A combined "pattern score" invites the same overfitting as AIR's strategy finder. If one is added later, its weights are chosen on older data and checked on newer, locked data.

## Packages, services and the paid add-on (decided 2026-11-22)

**A modular monolith:** separate packages with clean, service-shaped boundaries (JSON in, JSON out), but only one real separate service.

| Part | What it is | Runs as |
|---|---|---|
| **Engine** | indicators, signals, patterns, strength, signal log | library inside MarketStrategyBoard (could later become `marketstrategyboard-core`) |
| **MarketStrategyBoard app** | API + React UI | the main process |
| **`marketstrategyboard-backtest`** (paid) | track records, hit rates, full-history backtests, and the strategy finder (decided 2026-11-23: paid) | **in-process plugin.** It must run exactly the same `detect()` code as the live scan, so it uses the engine and never copies it |
| **News reader** | separate project / product | **its own service** (own data, own schedule, own dependencies such as an LLM key). MarketStrategyBoard calls a small API (e.g. `GET /events?currencies=JPY,USD&since=...` returning events with citations). If it isn't running, news filters show "news unavailable" and everything else still works |

If the backtest ever needs to be separate (a hosted version, heavy strategy-finder runs), the boundary already exists, so splitting it off is a small job.

**Strategy finder (end goal, like AIR's but built up in the UI):** includes an **overfitting view**: strategies are chosen on older data and the screen shows how they then did on locked newer data (the view that would have shown AIR's -0.03 design-vs-test correlation straight away).
- **Every found strategy gets a random human-readable name by default (Edward, 2026-11-23)**, e.g. "Amber Falcon" or "Quiet Harbour", so you can refer to it ("is Amber Falcon still beating a coin flip?") rather than to an id like `strat_4821`. The name is just a label: the strategy's `id` stays the stable key in files and the log, and the name can be renamed freely. Generated from a fixed word list, checked for clashes with existing names, never anything that reads like a promise ("Sure Win").

## Exits, targets and risk (Edward, 2026-11-23)

- **A strategy says where its stop and target go** (`exits` in the strategy file): each one in ATR multiples (`{"atr": 1.5}`), pips (`{"pips": 20}`), or at an indicator's level (`{"indicator": "Bollinger(20,2).lower"}`, mirrored for sells); the target can also be a reward multiple of the stop (`{"rr": 2}`). Default: 1 ATR each way (the same as the track record). An indicator stop sits exactly on the indicator; if that's on the wrong side of the entry, the plan says so rather than quietly moving it.
- **Risk:** `[risk]` in settings.toml: `account_balance`, `account_currency`, `risk_percent` (default 10,000 GBP, 1%). Each signal gets a **trade plan**: entry, stop, target, pips, reward:risk, **position size in lots** (risk money / (stop pips x pip value per lot)), money at risk and at target, in the account currency. Pip values are converted with the latest closes of the 28 pairs (`marketstrategyboard/risk.py`). Warnings for a wrong-side stop/target or a size below 0.01 lots.
- **Later:** the track record should use each strategy's own exits (and a coin flip with the same exits); loading/saving strategies comes with the strategy builder/finder.

## Plugin ideas (Edward, 2026-11-23)

All go through the same plugin socket (`marketstrategyboard.plugins`), so none of their code or heavy dependencies ever ships in the free app:

| Plugin | Status | Notes |
|---|---|---|
| **Backtester** (paid) | **built 2026-11-23** (backtests + strategy finder) | `MarketStrategyBoard-backtest`: track records (own exits, R, coin flip, quality buckets), signal import/export; next: full backtests and the strategy finder |
| **News reader** | idea | its own service; central-bank calendar first, then general news; news as filters and chart regions, always citing the source |
| **ML layer** | idea, much later | meta-labelling on the signal log, walk-forward only (see below) |
| **Live trading** | **parked (2026-11-23)**: Edward's own use only, not for sale | placing orders through a broker's API. Today "placing trades automatically" is a **non-goal**, so this would be a deliberate change: strictly opt-in, separate plugin, demo account first, hard risk limits (max size, max daily loss, kill switch), every order logged and linked to its signal, and a check of the FCA position before anyone else uses it. The OANDA adapter stays read-only; trading code would live only in the plugin. |

## Backtests and the strategy finder (paid; built 2026-11-23)

- **Backtest** (`backtest.py`): the strategy's signals over the whole history, scored exactly like the track record (own exits, bid/ask, R). Equity curve in R and in money (risking `risk_percent` of the running balance per trade), max drawdown, profit factor, worst losing run, per-trade Sharpe, and results by pair, timeframe and month. **Limitation shown with it:** every signal is taken even when trades overlap; no position limits or margin yet.
- **First finding (`core`, a year, 28 pairs):** 155,594 trades, 40% won, -0.31R per trade overall, but by timeframe: 15m -40,855R, 1h -6,259R, 4h -822R, **D +20.4R (52%), W +13.8R (57%)**. Spread is what kills short timeframes; the same rules are slightly positive on D and W.
- **Strategy finder** (`finder.py`): combines a trigger (10 candidates: RSI/Stochastic/CCI/Williams %R dips, Bollinger break, MACD/EMA50/Supertrend/Aroon crosses, Donchian breakout) with up to two filters (8 candidates on various timeframes) and an exit (4 options). Everything expensive is precomputed once (~1 minute: each trigger run, each trade scored under each exit, each filter checked at each event); then each combination is an AND of arrays (300 in ~0.3 s). Runs as a background job with progress.
- **Overfitting view:** ranked on the older 70% of history only; the newer 30% is the unseen test. Results show both, plus the design/test correlation across all candidates (high can just mean costs hit everyone alike; near zero means the ranking is luck). First run: the top find made +0.11R on design and -0.25R on test. Each find gets a random name and can be saved as a strategy (switched off).
- **Next:** position limits / overlap handling in backtests; strength filters and pattern triggers in the finder; walk-forward (several rolling design/test splits) rather than one split.

## Pattern metrics as percentiles (Edward, 2026-11-23: built)

Make metrics comparable by showing each as a **percentile**: "this double top's height is in the 82nd percentile of all double tops found on 1h over the last year". Every metric then reads 0-100% the same way, across metrics and families, with the raw value on hover. Distributions come from the full-history pattern searches (per family and timeframe), recomputed with each refresh. (Showing ATR sizes as % of ATR would only be cosmetic.)

Built: each pattern signal's numeric metrics get `pattern.percentiles` (0-100, ties counted half) against every pattern of the same type (bullish/bearish and breakout direction merged) on the same timeframe across all pairs, within the live scan window; shown as bars beside the raw values. A metric needs 10+ examples to get a percentile.

## Forming patterns: stricter, and in the signal list (Edward, 2026-11-23)

"Much too sensitive" (~60 at a time). A forming pattern now has to be worth watching: the last close within 1 ATR of the line it must close through (trend patterns: within 0.5 ATR of either line and still inside them), the shape known within the last `MAX_WAIT // 2` candles, at least 2 ATR tall; broadening formations are left out (they widen rather than coil). Typically ~5 now. They're computed on every refresh, logged on downloads as before, and shown at the top of the signal list (dashed "forming" pill, BUY?/SELL?, distance from the line) with a **Show forming** checkbox. `GET /api/forming/now`.

## Friendlier strategy builder (Edward, 2026-11-23)

Conditions are built in a dialog instead of typed: (1) choose price, an indicator or a pattern, with its settings, line and "candles ago"; (2) the comparison (crosses above/below, is above/below, rising/falling); (3) a number (quick levels from the indicator's range) or price/another indicator. Patterns just "confirm". The engine checks the text as you build (`GET /api/conditions/check`) and shows what it becomes for sells. "Type it instead" keeps the expert route; the saved text is unchanged. Triggers are labelled cards ("Buy when …", names, type explained); filter timeframes are in words; indicator-based stops use the same line picker.

## Strategy finder: risk choices and live status (Edward, 2026-11-23)

Before searching: a risk preset (**Cautious** wide stops 1.5-2 ATR, targets 1-1.5x, 100+ trades, drawdown <= 30R; **Balanced** 1-2 ATR, 1-2x, 60+, <= 60R; **Bold** 1 ATR, 2-3x, 40+, no limit), each fine-tunable: which stop distances and targets to try, timeframes, minimum trades, maximum design drawdown, combinations to try. While it runs, the status says which trigger and timeframe it's caching, trades found so far, and how many exits and filters each is checked against.

## ML layer plugin (Edward's idea, 2026-11-23: much later)

A plugin that adds machine learning on top of what the engine already records. Not designed yet; notes so the idea isn't lost:
- **The data is already being collected:** every logged signal carries its components (triggers, filters with values, pattern quality metrics), the first-seen time and the bid/ask, and the track record engine labels each one (win/loss in R). That is a ready-made, honest training set.
- **Most promising first use: "meta-labelling".** Keep strategies as they are, and train a model to estimate *which of a strategy's signals are likely to work* from their features (filters, strength, pattern quality, timeframe, volatility). It's a filter learned from data, and its value can be measured the same way as any filter: strategy-with-model vs strategy-alone, against a coin flip.
- **Ground rules (lessons from AIR):** no look-ahead in features; **walk-forward validation** only (train on the past, test on later, locked data); the same **overfitting view** as the strategy finder; results judged in R after spread, with sample sizes. AIR's ANN/XGBoost scaffolding can be a reference, not copied.
- **Packaging:** its own plugin through the same socket (`marketstrategyboard.plugins`), so heavy ML dependencies never touch the free app. Free or paid: undecided.

## Built 2026-11-23 (later): builder, generic verdicts, signal I/O, quality buckets, forming patterns

- **Verdict and score from filters** (no longer forex-specific): `filters agree` (all counted filters passed), `mixed` (at least half), `filters against`, `no filters`; score = % of counted filters passed. Currency strength is just another filter. A **reversal's own-timeframe strength check is shown but not counted** (`counts: false`): reversals fight their own timeframe by design.
- **Strategy builder (free):** `strategy_store.py` keeps your strategies as JSON in `%LOCALAPPDATA%\MarketStrategyBoard\strategies`, checked by the engine before saving. **Enabled ones run live** next to `core` and `patterns` (logged, track-recorded). New strategies get a **random human-readable name** (e.g. "Cobalt Summit"). Export/import as JSON (format_version 1); an id clash is refused (409) unless overwriting, or imported as a copy with a free id ("keep both"). Built-ins are read-only: duplicate to edit. The dashboard's **Strategies** dialog edits triggers, filters (with timeframe) and exits.
- **Signal panel in a modal** over the dashboard.
- **Signal log schema v3** (old logs migrated on open, keeping every row): source can be `imported`; a `forming` table.
- **Signal import/export (paid):** JSON or CSV from the add-on; imported rows keep first_seen, bid/ask, code_version and strategy, never count as this computer's live record, and a clash keeps the local row.
- **Track record by pattern quality (paid):** each quality metric splits a pattern strategy's backtested signals into thirds (lowest/middle/highest) with win rate and R per third (needs 10+ decided trades per third).
- **Forming patterns logged when first seen:** shape known (its last swing confirmed) but not yet confirmed by a close through its line, within its waiting window and not invalidated; with first_seen and bid/ask, once per pattern. Double/triple/H&S and trend patterns (trend ones have no side until they break); harmonics are complete at D, so they never "form". On real data: ~60 forming at a time, mostly broadening formations (their rule could be tightened). `GET /api/forming`. Not yet shown in the dashboard.

## Import and export (Edward, 2026-11-23)

- **Strategies, as JSON (free):** export any strategy to a `.json` file and import one back, e.g. to share with a friend or move between computers. Strategy files are already JSON (`strategies/core.json`), so this is the same format, plus a `format_version` so older files can be upgraded on import.
  - **Import is validated** the same way as loading: unknown indicators, bad conditions or a fixed price level that can't be mirrored are rejected with a clear message, before anything is saved.
  - **Id clashes:** importing a strategy whose `id` already exists asks to replace it or keep both (the copy gets a new id and name).
  - Imported strategies start with an **empty live record**: their signals are only logged from the moment they run here.
- **Signals (paid add-on):** export the signal log (all, or filtered by strategy / pair / dates) to JSON or CSV, and import signals back, e.g. to combine logs from two computers or keep a backup.
  - **Imported signals are labelled `source = imported`** and are never mixed into this computer's own live record, so a track record can't be padded with someone else's (or a doctored) history. Same rule as backfill: shown alongside, clearly marked.
  - Rows keep their original `first_seen`, bid/ask, `code_version` and `strategy`, so where they came from stays visible.

### How the paid add-on is gated

- **Backtest code never ships in the core** (no flag to flip). It lives in a **private repo** and is delivered only through Gumroad as a wheel (`pip install marketstrategyboard_backtest-x.y.z.whl`). Buyers get updates by downloading the new file from Gumroad.
- **Discovery:** the core looks for installed plugins via Python entry points (`importlib.metadata.entry_points(group="marketstrategyboard.plugins")`). A plugin registers its API routes (a FastAPI router) and tells the UI which panels it adds. `GET /api/plugins` lists what's installed.
- **Licence key:** checked against Gumroad's licence-verification API when it's first entered, then cached so it works offline. (Check Gumroad's current API details when building.)
- **Locked teaser in the free UI:** when the plugin is absent, the UI shows the count ("fired 38 times") and a locked "Track record 🔒: unlock with MarketStrategyBoard Backtest" panel.
- **Realistic about piracy:** Python is readable, and a determined person can share a wheel. The aim is to keep honest people honest, not DRM. Don't spend weeks on protection.
- **Portfolio tension:** employers can't see private paid code. Show it through a public demo notebook and screenshots, or walk through it in interviews.

**Built 2026-11-23** (Edward: the paid part must be separate so it can't ship by accident):
- **Free side:** `marketstrategyboard/plugins.py` loads whatever is registered under `marketstrategyboard.plugins`. A missing, broken or failing add-on is logged and skipped, never fatal. Add-ons serve routes under `/api/plugins/<name>/`; `/api/status` lists installed ones (with their `features`); `/api/strategy-stats` gives the free teaser (live signals logged) and says whether the track record is `locked` or `available`. Each signal's reasons have a Track record box: the count, then 🔒 or the add-on's summary.
- **Guard tests** (`tests/test_free_core.py`) fail if paid code leaks in: no `marketstrategyboard_backtest` imports, no paid-looking modules in the package, not a dependency, the add-on folder isn't inside this repo, and the **real built wheel** contains no add-on code, secrets or data (marked `slow`).
- **The add-on:** `Documents\MarketBoards\MarketStrategyBoard-backtest`, its own git repo, private on GitHub (`eddykent/MarketStrategyBoard-backtest`). Depends on `marketstrategyboard`, never the reverse. Only claims the `track_record` feature when licensed, so an unlicensed install still shows the free teaser.
- **Placeholders, clearly marked there:** licence checking (a `MARKETSTRATEGYBOARD_BACKTEST_DEV_KEY` development shortcut for now; never release with it) and the track record engine.

## Charts (v0.2, built 2026-11-23)

**Plotly.js** (finance bundle, MIT, no on-screen attribution; Edward's choice over Lightweight Charts and matplotlib). AIR used Plotly too, so the look carries over.
- **Click a signal row** → its reasons plus a chart of that pair, centred on the signal, with timeframe buttons.
- **The chart draws what the signal is made of:** `GET /api/chart/{pair}?tf=&conditions=...` takes the signal's condition strings and returns the candles, every series they use (price-like ones over the candles, oscillators in their own panels) and their levels. Any registered indicator charts with no chart code of its own.
- **Markers:** the signal's own trigger as large triangles, the strategy's other signals small and faint. Buy = blue under the candle, sell = red over it.
- **Filter strip (the v0.2 "filter zones"):** one row per filter (currency strength on the signal's timeframe and the next one up, then the strategy's own filters), coloured in the side's colour where it would pass, grey where it would block. Candles where every filter passed get a faint background. Other timeframes use only closed bars, as in the engine.
- **Colours (Edward, 2026-11-23): buy is BLUE** (his favourite colour) across the whole dashboard, sell red. Candles use AIR's palette: bullish `rgba(0,100,255)`, bearish `rgba(255,70,70)`; the signal candle is highlighted amber.
- Plotly loads only when a chart first opens, so the dashboard itself stays small.
- **Still to do:** a chart for any pair without picking a signal first.

## API (v0.1, built 2026-11-22)

`python -m marketstrategyboard serve` runs FastAPI on `127.0.0.1:8000` (this computer only). Interactive docs are at `/docs`.

| Endpoint | Returns |
|---|---|
| `GET /api/status` | data age, last/next refresh, busy flag, errors |
| `GET /api/strength?method=rsi` | heatmap rows (currency × timeframe) |
| `GET /api/signals?method=rsi&bars=1&agree=false` | ranked signals with verdicts |
| `GET /api/candles/{pair}?tf=1h&bars=200` | OHLC for charts |
| `POST /api/refresh` | download and rescan now |

On start it serves the cached data at once, then downloads anything new in the background, then refreshes about 20s after every candle close. A failed download keeps the old results. Possible improvement: skip refreshes while the FX market is shut at weekends.

## Roadmap (each layer usable before the next starts)

| Version | Delivers |
|---|---|
| **v0.1** | OANDA adapter, resampling, 28-pair currency strength heatmap (currency × timeframe), signal list from 3–4 indicators (RSI, MACD, Bollinger, ATR) |
| **v0.2** | Click a signal to open a chart with indicators drawn and strength filters shown as background zones (red "do not buy" / green "do not sell"). **Track record for each signal:** past occurrences on that pair/timeframe and how often price reached +1×ATR before −1×ATR |
| **v0.3** | Chart patterns as signals, vectorised across instruments, each with quality metrics (see "Chart patterns and quality metrics"): Donchian breakouts, double/triple tops and bottoms, then wedges and triangles (rewritten), then harmonics (ported from AIR) |
| **v0.4** | News: central bank calendar first, then general news, used as filters with citations shown on the signal |
| **v0.5** | Strategy designer: combine indicators, patterns and filters, and show when and why each one fires |
| **v0.6** | Full backtesting of designed strategies: equity curve, drawdown, win rate, Sharpe, spreads and costs, position sizing. A possible paid upgrade, overlapping with the Backtest Kit |
| **v1.0** | Packaged for Gumroad (installer, setup guide, bring-your-own API key) |

---

## Selling: decisions already made

- **Gumroad download first**, bring-your-own API key. £0 running cost, no data redistribution.
- **Hosted subscription later**, only if Gumroad sales show demand. It needs a commercial data licence, logins and billing.
- **Paid backtesting add-on (leaning towards, 2026-11-21).** Backtesting (v0.6) is sold separately on Gumroad as its own package, `marketstrategyboard-backtest`, which plugs into MarketStrategyBoard when installed. Only buyers get the download. Gumroad sells and delivers the download (with a licence key); it does not host the app.
  - Design rule: the core app must work fully without the add-on, and must find and load it if present (a simple plugin hook). Keep backtest code out of the core repo.
  - Open: is the core app free (to grow users) or paid too? Possibly a bundle discount with the Backtest Kit.
- **Present it as an analysis tool, not a signals service.** Show the reasons; the trader decides. Clear risk disclaimers.
- **No secrets in the repo.** API keys live in a local settings file that is git-ignored (lesson from AIR's `config.ini.txt`).

## Open questions

- [ ] Check the FCA position on selling an FX analysis tool / subscription before charging (FCA guidance or an adviser).
- [ ] Data provider terms: confirm OANDA's API terms allow personal use inside a third-party tool.
- [x] Currency strength method: **both built, RSI is the default** (2026-11-22). Over a year of real data they correlate at about 0.84 and agree on direction about 83% of the time, but pick a different strongest currency about 35-40% of the time. Stochastic values run about 2.5x larger, so any thresholds must be set per method.
- [ ] Weekly (and to a lesser degree daily) strength is thin on 1 year of history: about 52 weekly bars, 14 of them used to warm up the indicator. Fetch more history for D/W, or download D/W candles directly.
- [ ] Which signals count as "promising" in v0.1, and how they're ranked.
- [x] Download bid/ask candles as well as mid (done 2026-11-24: see "Spreads: real bid/ask")
- [ ] Partial candle exit check: use lower-timeframe bars to settle candles that hit both the stop and the target (see "Backtest fill rules").
- [ ] Mid-candle signal logging: how often to scan the live candle, and how to store a signal that disappeared (a `repainted` flag, or a `last seen` time?).
- [ ] Keep the server running more (e.g. start with Windows) so the live log has fewer gaps?
- [ ] **Mobile app (idea 2026-11-23, not a priority):** a free app plus a paid version with backtests, via the app stores, instead of Gumroad. Needs a hosted backend (the phone shows results; a server runs strategies), and so a data licence that allows redistribution; app-store fees (15-30%) and in-app purchase rules; FCA check applies here too. See the 2026-11-23 discussion.
- [ ] Desktop packaging for v1.0: browser app plus local server, or a wrapper (e.g. Tauri/Electron)?

## Spreads: real bid/ask, the spread chaos, and stop modes (2026-11-24)

**Data (free core).** OANDA candles are downloaded as `price=MBA` (mid, bid and ask in one request). The cache keeps
`open/high/low/close` as the MID (so the engine is unchanged) plus `bid_open..bid_close` and `ask_open..ask_close`.
`python -m marketstrategyboard spreads backfill` fills in bid/ask for older candles (a year of all 28 pairs: about
110 s). CSV sources have no bid/ask: everything falls back to mid +/- an assumed spread, and spread filters block.

**Spread profile (free).** `spreads [PAIR]` on the command line, `GET /api/spreads`, and the "Spreads by hour" card:
median spread in pips per pair and New York hour. On a year of OANDA practice data every hour is flat except
17:00 New York (the rollover, 22:00 UK): EURUSD 4.4 vs 1.7 pips normally (2.6x), AUDNZD 15 vs 2.7 (5.6x),
GBPJPY 24.7 vs 3.6 (6.9x).

**Spread filters (free, in the builder like any indicator).**
- `SpreadATR(n)`: the spread (wider of open and close) as a fraction of ATR, i.e. cost in candle sizes.
  NaN without bid/ask, so a filter on it blocks rather than guessing.
- `Rollover.to` / `Rollover.since`: minutes until / since 17:00 New York (daylight saving handled).

**Fills (paid backtests, all modes).** Buys fill at the ask, sells at the bid, using the stored bid/ask where known.
A stop the price GAPS through (the candle opens past it, e.g. after a weekend or at a wide-spread open) fills at
that open, so a loss can be worse than -1R. A target that the price gaps through fills at the better open.

**Stop modes (paid; `python -m marketstrategyboard_backtest stop-modes [STRATEGY]`, `/api/plugins/backtest/stop-modes`,
and the Stop modes panel in the builder).** The "chaos window" = candles overlapping 16:45-18:00 New York, plus
any candle whose spread is over 3x the pair's median. Only on 15m and 1h: on 4h and longer every bar contains
the rollover.

| mode | inside the window | risk |
|---|---|---|
| broker | normal stop on bid/ask | spread spikes take you out |
| none | no stop at all | real moves in the window (news, flash crashes) run unchecked |
| mid | stop only if the MID reaches it; exit at the bid/ask then | wide-spread exits |
| close | exit only on a candle CLOSE past the stop, at that close | can run far before the close |
| guarded | close-based + a hard disaster stop at k x the stop distance (default 2) | capped tail |
| flat | no entries in or right before the window; close open trades before it | gives up those trades |

**First findings (core, a year, 15m + 1h, 28 pairs, real bid/ask):**

| mode | trades | avg R | total R | worst trade | losses < -2R |
|---|---|---|---|---|---|
| broker | 144,037 | -0.379 | -54,608 | -10.57 | 854 |
| none | 143,989 | -0.333 | -47,941 | -10.99 | 453 |
| mid | 143,998 | -0.366 | -52,761 | -11.00 | 1,718 |
| close | 144,020 | -0.364 | -52,436 | -10.02 | 933 |
| guarded (2x) | 144,024 | -0.373 | -53,789 | -10.57 | 1,074 |
| flat | 135,721 | -0.332 | -45,020 | -2.44 | 2 |

- 6,314 of 89,744 losses (7%) were stopped by the spread alone (the mid never reached the stop). Kept open, 40%
  went on to win and 59% lost anyway: average -0.69R instead of -1R.
- "No stop" has nearly the best average but the worst single trade: the tail risk is real, not theoretical.
- "Flat" wins on every count: best average, and its worst trade is -2.4R instead of -10.6R (it is also out of the
  market over the weekend, since the Friday close is a rollover).
- The -10R losses in the other modes are gaps through tight 15m stops (weekend opens, wide-spread opens).

**Spread filters on entries (same data, core on 15m + 1h):**

| variant | trades | win % | avg R | total R |
|---|---|---|---|---|
| no filter | 144,037 | 37.7 | -0.379 | -54,608 |
| SpreadATR below 0.25 | 30,960 | 43.5 | -0.207 | -6,401 |
| SpreadATR below 0.15 | 7,720 | 45.2 | -0.150 | -1,156 |
| 1h either side of rollover | 135,585 | 38.4 | -0.359 | -48,674 |
| SpreadATR < 0.15 + rollover | 7,619 | 45.4 | -0.145 | -1,103 |

Cost relative to candle size matters far more than the clock: trading only when the spread is small next to ATR
cuts the loss per trade by more than half. Core still loses after costs, so costs explain much of the loss but
not all of it: core itself has no edge on short timeframes. Next: spread filters in the strategy finder's
filter list; news windows as a second kind of chaos window (with Market Mood Board / an economic calendar).

## News from Market Mood Board (built 2026-11-24)

Market Mood Board (MMB) stays a separate app; MarketStrategyBoard reads its API (`marketstrategyboard/news.py`).
Without MMB running, news is unknown: `news_mood` is NaN, a news filter blocks, charts show no news.

- Settings `[news]`: `enabled` (default true), `url` (default http://127.0.0.1:8766), `lag_minutes` (default 15).
- **On the candles:** after loading, the board attaches `news_mood` to each pair's base candles: MMB's mood of the
  base currency minus the quote's (-2..+2), from `/api/history` (7 days, hourly), cached 10 minutes. The lag rule
  (MMB DESIGN, "a news lag"): a candle closing at t uses the mood computed at or before t - lag. Before MMB's
  window: NaN, never a stale value. Resampled as the last value (known at the bar's close).
- **Filter:** `NewsMood` (oscillator, centre 0, mirrored for sells), e.g. `NewsMood above 0.1`. Mood already fades
  on MMB's side (half-life 24 h) and counts each story once however many outlets carry it (story clustering).
- **Charts:** `/api/chart/{pair}` returns `news` (stories about either currency in the chart's range, from
  `/api/sentiment?instrument=PAIR`, with `effect` on the pair). Default: clear-cut stories only
  (`news_neutral_max=0.7`). Drawn as a marker at the top of the price panel per candle (hover lists the
  headlines), and a full-height dotted line where that candle's net effect is strong (|net| >= 0.6, faint).
  Blue = good for the pair, red = bad. Click "News" in the legend to hide the markers.
- `/api/status` reports `news` (url, error, lag).

**Known limits / next:** MMB's history covers days, not a year, so backtests with news filters only judge the
recent weeks. MMB tags many general stock articles to USD (the "$" sign): noisy for USD pairs; worth tightening
in MMB. News windows (scheduled releases) as a second chaos window for the stop modes needs an economic calendar.
- **No news = filter ignored (Edward, 2026-11-24):** a filter on `NewsMood` passes where the news value is unknown
  (Market Mood Board not running, or before its history), and the signal's filter shows "(ignored: no news)".
  The status bar warns when Market Mood Board can't be reached. Backtests therefore treat news filters as
  "no opinion" before MMB's history starts.
- **Contrarian news filters:** filters are written for the buy side and mirrored, so `NewsMood below -0.1` buys on
  bad news and sells on good news; `NewsMood above 0.1` follows the news.
- **Economic calendar (decided 2026-11-24):** official calendars, collected by Market Mood Board (fundamentals),
  read by MarketStrategyBoard (technicals) over its API, like news.
- **Economic calendar in MarketStrategyBoard (2026-11-24):** `news.py` reads Market Mood Board's `/api/calendar`
  (high-impact releases for either currency). Candles get `news_event_to` / `news_event_since` (minutes from the
  candle's open to the next / since the last release; scheduled, so no lag). Filter indicator `Event` (`Event.to`,
  `Event.since`), e.g. `Event.to above 60`; ignored like news when there's no calendar. Charts: an amber line at
  each release (labelled with the currency, hover for the title; medium impact dashed).
- **Stop modes + releases:** the chaos window also covers 30 minutes either side of high-impact releases. Core,
  15m + 1h, a year: "no stop in the window" now has a worst trade of -14.75R (a release ran through it); "out
  before the window" stays best (avg -0.331R, worst -2.44R, 9,220 trades skipped).

## Ideas batch 1 (built 2026-11-24, from Edward's MyNotesBoard ideas)

- **Pivots** (`engine/levels.py`): classic floor pivots from the previous 17:00-New-York trading day: P, R1-R3,
  S1-S3 (price kind, R<->S mirrored). e.g. `close crosses_above Pivots.r1`.
- **ICT concepts, from candles** (no order-book data needed): `FVG` (three-candle fair value gap >= min_atr x
  ATR; bull/bear events + sizes in ATR), `LiquiditySweep` (takes the n-candle low/high, closes back inside),
  `BOS` (close through the last CONFIRMED swing; its own strictly causal swing finder, because
  patterns.pivots tidies swings with later candles and failed the look-ahead test), `OrderBlock`
  (displacement candle after an opposite candle; the block's low/high carried forward).
- **Cycle** (Fourier): dominant cycle in the last n closes (detrended, Hann window, peak refined between bins),
  `period`, `sine`, `lead`; turns near `Cycle.sine crosses_above Cycle.lead`.
- **Exit signals:** strategies can have `exits.when` (a condition for buys, mirrored for sells). Backtests,
  track records and stop modes close an open trade at the close (bid/ask) of the first candle where it holds
  (CLOSED, won or lost by R). Builder: "Exit signal" field. The finder doesn't search exit signals yet.
- **Correlations and lead-lag** (`correlations.py`, `correlations` CLI, `/api/correlations`, dashboard card):
  same-candle correlations of returns, and lagged ones (leader k candles earlier vs follower now) with a
  Bonferroni-corrected significance line. First look, 1h, 3,000 candles: strongest lead-lag |r| 0.067 vs a
  corrected line of 0.0775: no reliable lead-lag (same-candle: EURJPY/GBPJPY 0.90, EURUSD/GBPUSD 0.84).

**Next (batch 2, Market Mood Board):** CFTC Commitments of Traders ("whales"), OANDA retail positioning, rate
differentials, commodity prices. **Batch 3 (add-on):** alpha / annualised Sharpe, portfolio weights across
strategies. ARIMA and forecasting go to the planned ML board. Not possible as hoped: Twitter (paid API), eToro
(no public positions API); Reddit needs a registered app.

## Ideas batch 2: outside data as filters (built 2026-11-24)

Each comes in as a column on the candles, is ignored (with a note on the signal) when unknown, and mirrors for sells.
- **COT** (`news_cot`, from Market Mood Board): base currency's 3-year CFTC COT index minus the quote's (-100..+100),
  counted from the Friday 15:30 New York release. First study (1 year of 15m data, 28 pairs): fading extremes
  (|COT| > 50) gave no reliable edge at 1, 2 or 4 weeks (t < 1). A context tool, not a signal.
- **Retail** (`books.py`, `book_retail` / `book_orders`): OANDA's order and position books, % of OANDA's retail
  traders long and % of pending orders that are buys (each minus 50). Read-only, same token; history goes back
  years (one request per snapshot). `books backfill [--days 365 --every 4h]`; the live refresh tops up hourly.
  Each snapshot counts 20 minutes after its time. Usually read contrarian.
  OANDA publishes books for 14 of the 28 pairs (the majors and the big EUR/GBP/AUD crosses with USD/JPY); the
  other 14 (e.g. CADJPY, NZDJPY, AUDNZD) get no Retail value, so the filter is ignored there. A year at 4-hour
  spacing (about 1,600 snapshots per pair) took 28 minutes.
  **First study (2026-11-24, 14 pairs, 1 year, 4-hourly, entry 20 min after each snapshot):** retail long %
  only ranged 56-65% on every pair all year, so a fixed 70/30 rule never fired. Fading each pair's own extremes
  (z > 1.5 vs its last ~30 days) made +0.3 bp (4h), +1.1 bp (1 day), +4.2 bp (1 week) per trade, t < 1.1 on
  non-overlapping samples: no edge, and about a 1.7 bp spread eats the short horizons. Correlation of positioning
  with the next move: 0.00. **Caveat:** the token is a practice account, and the practice server's books may
  reflect demo traders rather than real clients (the flat ~62% long everywhere suggests so). Worth re-running
  with a live-account token before writing Retail off.
- **Crowd** (`news_crowd_ig` / `news_crowd_myfxbook`, 2026-11-25): retail positioning that isn't OANDA's, from
  Market Mood Board's `/api/positioning/history` (IG's client sentiment, Myfxbook's community outlook; Edward's
  own free accounts, entered in MMB Setup). % long minus 50 like Retail; outputs `ig`, `myfxbook` and `both` (the
  average of whichever have a value). Each reading counts from when MMB read it and goes **stale after 2 hours**
  (a source that stops is unknown, not frozen). A pair MMB lists the other way round is flipped. No history before
  the day the accounts were set up, so backtests only cover from then on. Study it like Retail once there are a
  few weeks of readings: does IG's or Myfxbook's crowd swing more than OANDA practice's flat ~62%?
- **RateDiff** (`news_rate_diff`, from Market Mood Board's BIS policy rates): base rate minus quote rate,
  % a year (the carry). Each change counts from the end of the day it took effect.
- **Commodity** (`commodities.py`, `ext_commodity`): OANDA hourly candles for oil (CAD), copper and gold (AUD);
  no NZD link (OANDA has no dairy price). The pair's basket is base minus quote in log price; `Commodity.change`
  = % move over n candles. `commodities --update` also checks the link: daily return correlation with the basket
  over a year is AUDUSD +0.63, AUDCAD +0.57, EURCAD +0.43, but USDCAD about 0: oil rose with the US dollar this
  year (EURUSD vs oil -0.36), cancelling CAD's oil link. Use it on AUD pairs and CAD crosses.

## Finder v2, AND triggers, trade tables, signal history (Edward, built 2026-11-25)

- **Several triggers = AND** (Edward). A strategy can say `"trigger_logic": "all"` with `"trigger_within": 3`: a
  signal needs EVERY trigger to have fired within the last 3 candles (same pair, timeframe and side), and is
  created on the candle where the last one fires. "any" (each trigger alone, OR) stays the default, so old
  strategies are unchanged. The builder offers both once there are two or more triggers
- **Finder options:** backtest window (all / 6 months / 1-5 years), triggers up to 3 (AND), filters up to 6,
  exit signals without / with / both, stop mode, random sample (up to 50,000) or every combination (grid, up to
  200,000), 10 results. 6 more filters in the pool (14): SRZone, SmoothSlope, Pivots, ADX > 20, RSI > 50 same
  timeframe, EMA(200) daily. 3 exit signals: RSI back over 70, close under EMA(20), MACD turns down
- **Batched, pausable:** the finder runs in batches of 500 combinations; Pause / Resume / "Stop and show
  results" (ranks what it has tried so far) work while caching too. Paused state lives in memory: a restart
  of the board loses it
- **Details per find:** triggers, filters and exits in words; trades per month, win rate, average win/loss,
  profit factor, total, 95% ranges for design and test, pairs in profit, best/worst pair, results by timeframe
- **Checked:** the finder's AND gives exactly the trades the saved strategy gives when run (a test)
- **Backtest:** stop mode choice (the strategy's own, `exits.stop_mode`, or any mode); every trade in a
  sortable, searchable table (newest 20,000; the stats use all)
- **Signal history** card (folded by default): every logged signal with its strategy's name, sortable,
  searchable, filter by strategy and result; with the add-on, how each went under its strategy's exits
- **Exit signal** in the builder: its own card, condition full width (was squeezed into a 70 px label column)
- **Why longer timeframes look better** (Edward's observation; core strategy, 1 year): R per trade 15m -0.41,
  1h -0.28, 4h -0.17, D -0.03, W +0.09 (104 trades only). The spread explains most of it: the median stop is
  6 pips on 15m but 71 on D, so a 1.5-pip spread costs ~0.25R per trade on 15m and ~0.02R on D. Longer
  timeframes are cheaper to trade, not proven better; W has too few trades to judge
- **Limit found:** the board holds ~1 year of candles, so a finder window over 1 year is the same as "all"
- First real run (4h + D, 2 AND triggers, up to 3 filters, 3,000 of 103,400 combinations): all 10 best held up
  on the unseen test (+0.07 to +0.90R) but on 9-46 test trades each; design/test correlation 0.29. Most use
  "close under EMA(20)" as the exit signal and EMA50 cross as one trigger. Promising, too few trades to trust

## Finder v3 (Edward, built 2026-11-25)

- **Bug fixed:** trades closed by an exit signal were left out of the finder's ranking (only stop/target hits
  counted), which flattered every find with an exit signal; it's why "close under EMA(20)" filled the first
  top 10. With them counted, the design/test correlation of the same search fell from 0.29 to -0.04: the
  ranking was mostly luck. Earlier finder results should be ignored
- **Pairs:** search all pairs (default) or a chosen few; fewer pairs = much faster caching
- **Best / worst pairs per find** (5+ trades), each with design and unseen test results
- **Pause survives a restart:** pausing saves the cached trades and progress to `<cache>/finder/paused.pkl`;
  after a restart the finder shows the saved search to resume (or stop, to rank what it has). Removed when
  the search ends or a new one starts. Tested on real data: paused while caching, board restarted, resumed
- **Parameter tuning** (second stage, "Tune the best N", default 3): coordinate descent on each trigger's
  settings (RSI period and level, EMA length, Bollinger width...; 10 grids in `TUNABLE`, all values checked to
  parse). One step up/down per setting, taken only if it adds >= 0.02R per trade on DESIGN data with enough
  trades; up to 3 passes. Reports the steps, the average one step away (broad hill vs sharp peak) and the test
  result, which tuning never saw. Each trigger version is cached once and reused. A tuned find saves as its
  own strategy ("... (tuned)")
- First real run (4h + D, 2 AND triggers, 3 filters, all pairs): one of 3 tuned finds changed (Williams %R
  level -80 -> -85): design +0.47 -> +0.60R, test +0.39 -> +0.20R. Tuning bought design performance that the
  unseen data didn't confirm: overfitting, shown honestly. The finds have 20-50 design trades; more history next
- **The finder's exits:** every stop distance x target ticked (balanced: 3 x 3 = 9), each with no exit signal
  or one of 11: every trigger reversed (Edward: an exit signal is just a trigger the other way) plus close under
  EMA(20). Caching scores each trade 9 x 12 ways instead of 9 x 4: roughly 3x slower with exit signals on.
  Not yet: trailing stops, time exits
- **Max combinations** (Edward, 2026-11-25; replaces "random sample / every combination"): a number, or blank for
  all of them. Combinations are numbered and visited in a shuffled order without a list (k -> (k*a + b) mod
  total, a sharing no factor with total, so each exactly once), and only the best 200 plus a 20,000 sample for
  the design/test correlation are kept: memory stays flat even for 100+ million. Pause / resume as before
- Real run (4h + D, 2 AND triggers, up to 3 filters, 11 exit signals, 2,000 of 310,200): 61 s in all; 9 different
  exit signals in the top 10; design/test correlation -0.02 (still luck on one year of candles)

## Still to do (updated 2026-11-25)

### Done
- ✓ v0.1-v0.3: strength heatmap, signals, charts, track records, chart patterns with quality metrics
- ✓ v0.4 news: Market Mood Board news, economic calendar, NewsMood / Event filters, news lines on charts
- ✓ v0.5 strategy builder; v0.6 backtests, finder and stop modes (paid add-on)
- ✓ Real bid/ask candles, spread profile, SpreadATR filter
- ✓ Exit signals, pivots, ICT concepts (FVG, sweeps, BOS, order blocks), Fourier cycle (Kept #8, #15)
- ✓ Correlations and lead-lag up to 10 lags (Kept #8)
- ✓ Backtest metrics (~35: CAGR, Sharpe, Sortino, Calmar, SQN, Kelly, t-test, alpha/beta vs buy and hold...)
  and winning/losing over time (equity + drawdown, R per month, rolling win rate and R per trade)
- ✓ NewsClusters filter (Market Mood Board v0.5): consensus (how one-sided the last few hours of news are, 0..1,
  same for buys and sells) and stories (distinct, last 24 h). NewsMood stays. Charts show one marker per story
  (copies across sources folded in, "N sources" in the hover). Not testable yet: news is dense only from Nov 2026
- ✓ Match (AIR's MatchPattern, Kept #22, `engine/analogs.py`): the 20 past stretches most like the last 10 moves
  (volatility-scaled), from a rolling haystack of the last 500 candles whose next 5 candles had already happened,
  so no match can be itself; bias / move / error. Passes the look-ahead test. Real data (28 pairs, 1 year): no
  edge, |bias| >= 0.4 right 50-52% at 15m/1h/4h. Speed: 29 s for all pairs on 15m
- ✓ Smooth / SmoothSlope (Fourier denoise, Kept #27): each trailing window mirrored, only the 4 slowest waves kept;
  value, slope and curve (in typical one-candle moves; usually ~0.04, steepest tenth above 0.1). Real data: steep
  slopes right 48.5-48.7% over the next 5 candles at 1h/4h (+0.4 to +0.7 bp): a description of trend, not a forecast
- ✓ More pivots: PivotsW and PivotsM (previous week / month), Camarilla (R1-R4/S1-S4) and FibPivots (daily)
- ✓ Support and resistance (SR: the nearest zone below / above as prices; SRZone: distance in ATR and strength):
  confirmed swing highs/lows of the last 300 candles (only from the candle that confirms each), merged within
  0.25 ATR, at least 2 swings; a broken resistance becomes support by itself. Recomputed only when a swing
  arrives or ages out. `scripts/sr_study.py`-style check (28 pairs, 1 year): after a touch, zones held (1 ATR away
  before a close 0.5 ATR through) 46.3% (1h) / 46.9% (4h) vs 45.5% / 46.5% for made-up levels at the same
  distances: no better than random (z 1.2 / 0.3); 3+ swing zones no better either. A first, unfair baseline
  (made-up levels under the candle's low) had zones looking WORSE than random (z -5.2)
- ✓ Charts and signals open in 2-3.5 s again (were 17-20 s): the wait was Market Mood Board's sentiment call, now
  windowed; the chart itself takes 0.5 s and news is kept 10 minutes per pair
- ✓ Data feeds card (`/api/feeds`, `feeds.py`): for every outside-data filter, how much of the week is filled
  in, how many pairs have a value now, latest values per pair; partial fields (books, commodity links) only
  flag pairs that lost data. Found on day one: Market Mood Board timeouts after the backfill, and failed
  fetches cached for 10 minutes (now retried after 60 s)
- ✓ `news-reaction` study (`reactions.py`, Kept #38): how each currency's index moved after strong stories.
  First run (2026-11-24, 1,192 strong live stories over a month, each currency's index vs the other seven,
  clock from 15 min after the story): 1 h -0.02 bp (t -0.09), 4 h +0.26 bp (t 0.53), 1 day +2.0 bp (t 1.74)
  against typical moves of 2.8 / 5.7 / 15.9 bp. No reaction within hours; a weak, not significant hint at a
  day. |score| >= 0.8 is no better. Re-run as the news history grows
- ✓ NewsVolume filter: news flow vs usual (Kept #37). Also fixed: USD news timed out (history took 5.8 s against a
  5 s timeout), so NewsMood and NewsClusters were silently missing on every USD pair; timeout now 30 s
- ✓ RiskMood filter: Market Mood Board's risk on / risk off gauge, the same for every pair (Kept #20)
- ✓ Batch 2: COT, Retail (order/position books, Kept #30), RateDiff and Commodity filters
- ✓ Housekeeping (Kept #28): the old build folder (with an fxboard copy) and the FXBoard data folder removed
- ✓ Crowd filter (2026-11-25): IG and Myfxbook retail positioning from Market Mood Board (ig / myfxbook / both,
  stale after 2 h). No readings until Edward's accounts are in MMB Setup
- ✓ `between` condition (Kept #53), with tuning of both bounds and the condition dialog option
- ✓ Divergences (Kept #51): RSI, MACD line, MACD histogram, Stochastic, CCI; regular + hidden; `keep` for filters;
  lines on charts with the oscillator panel
- ✓ Bounces, breakouts, retests, fakeouts (Kept #52) at SR zones, daily and weekly pivots; break margin 0.5 ATR;
  the SR rule that could never fire fixed
- ✓ Customer wiki frame (Kept #55) in `wiki/`, first guide (divergences, bounces, breakouts)

- ✓ Finder v2 (2026-11-25): window, up to 3 AND triggers and 6 filters, exit signals with/without/both, stop
  mode, grid search, pause/resume/stop, 10 results with details; backtest trades table and stop mode; signal
  history with results; exit signal layout fixed (see "Finder v2" above)

### Not done yet
- MORE HISTORY: ~1 year of candles limits the finder window and makes most finds too small to trust (next).
  Edward's idea (2026-11-25): a Setup option "history to keep" (1-5 years), shown only with the Backtest add-on;
  fetch only what's missing. Today raising history_days does NOT fetch older candles (the cache only tops up
  after its last candle): needs a "fetch older" step. Books already fill gaps (`books backfill --days N`)
- ✓ Finder v3 (2026-11-25): resume after a restart, choose pairs, best/worst pairs per find, parameter tuning,
  exit-signal trades counted (see "Finder v3")
- ✓ Finder v4 (2026-11-25, Edward): exit signals for every indicator, optional cuts, rank on average R / low
  end of the range / Sharpe / win rate, local search and a genetic algorithm next to random (details in the
  add-on's DESIGN.md). The finder dialog has Algorithm, exit set, Cuts on/off and Rank on controls
- ✓ Edward's UI review (changes-20261125.txt), 2026-11-25: "Instruments" in the top bar; Data feeds in a
  pop-up; Signals card with Latest / History tabs, Verdict / ATR / Score columns off, Stop loss / Take profit on,
  "completed candles" explained, Export / Import buttons with dialogs (last N days / newest N; import under a
  strategy name); strength filters name their method (RSI / Stochastic) and timeframe; Spreads by hour card
  dropped; correlations fetch every lag up to 10 when opened; Strategies dialog closes only from Close, Export /
  Import buttons, red Delete with confirm, padlocked backtest panel without the add-on; finder form as a table,
  max-combinations arrows fixed (min 0), % at the right of the bar, cuts only sort (badges), Tune per result,
  green Save, Stop-while-caching ranks the cached triggers, exit set default back to the 11; backtest: bad
  numbers coloured, taller drawdown / R-per-month panels, smoothed win rate vs 50% and overall, instrument /
  timeframe filters, Exit column (take profit / stop loss / exit signal / time limit), "Held" tooltip, Instrument
- PARKED with the chart overhaul (Edward): busy default chart, pattern labels near their pattern, BID / ASK as a
  switchable view (TradingView-style indicators done 1 Dec, Kept #201; clearer panels #90; speed #84);
  "Entry price" column (parked by Edward)
- Finder exits: trailing stops and time exits (close after N candles) as more exit choices
- Finder: news, Event, COT/Retail/RateDiff/Commodity filters (exit signals done); track record split by news
- Finder pause survives a restart (save the cache to disk)?
- Retail and COT studies on longer history (daily candles back to 2021)
- Rename to MarketStrategyBoard? Decide once, before selling (Kept #23, low priority)
- Open questions above: FCA position, OANDA terms, partial-candle exits, desktop packaging
- PARKED (Edward, 2026-11-24): portfolio weights across strategies and one trade per group of correlated pairs
  (Kept #19). Probably a separate tool, most useful once stocks come into MarketStrategyBoard
- v1.0: packaging for Gumroad (installer; Kept #21 on C++ vs packaging)

## Edward's notes, 2026-11-26 to 28 (Kept #75-#95, filed 2026-11-28)

**Bugs first**
- Kept #77: "Stop and show results" hangs while history is still loading; it must cancel the load.
- Kept #80: copying a strategy loses the exit in the UI (a bat harmonic exit showed as "add an exit"), and names get "(copy)" on the end.
- Kept #81: a strategy was +R in the finder and -R when backtested again. First suspect: the backtest didn't get the finder's exact instruments/timeframe; second: in-sample vs out-of-sample. Investigate before trusting any find.

**Finder**
- Kept #76: progress while loading history; memory and CPU use shown throughout.
- Kept #78: don't recompute history that's already calculated (cache it); several workers, default 4.
- Kept #79: view more (maybe all) results, sortable.
- Kept #94: custom "indicator selection" (separate for triggers, filters, exits), with parameters, same indicator allowed more than once.
- Kept #95: drop duplicate indicators and near-duplicates (new similarity-score parameter, e.g. overlap of firing times), to cut combinations.
- Kept #93: exit filters, added later or tested only at the tuning stage on the backtest pane.

**Backtest and strategies**
- Kept #86: move strategy tuning into the backtester.
- Kept #82: remove the signal column from trades; tabbed heat maps (instrument x timeframe, plus an "all instruments" row) at the top of the backtest tab.
- Kept #89: strategies get an index and a created date (immutable, shown on the form), sorted newest first.
- Kept #83: track record records which signals? Only a saved strategy's signals.
- Kept #87 (PARKED): noise injection for robustness; it means recapturing history. Claude to propose other robustness checks (walk-forward, parameter neighbourhoods, instrument hold-out, Monte Carlo of trade order).

**Indicators and data**
- Kept #75: volumes and volume indicators; check OANDA covers stocks, otherwise add another broker (e.g. IG) and switch.
- Kept #92: MA fan-outs (price > 20 > 50 > 200), configurable, any MA type (EMA, SMA, WMA...), as triggers, filters and (optionally) exits.
- Kept #91: candlestick patterns (breakouts on the same timeframe, filters on higher ones).
- Kept #85: check the lead-lag correlations are cross-correlations over several lags.

**Charts and UI** (part of the parked chart overhaul, now wanted)
- Kept #90: patterns span more candles (parameter); each chart's key on its own chart; charts clearly separated; keep sync scroll.
- Kept #88: tooltips on everything without an explanation (e.g. each pattern's settings).
- Kept #84: startup and chart loading feel slow; profile.

## Kept #81 fixed (2026-11-28, uncommitted for Edward to review): finds keep their scope

**Cause:** a saved find kept its triggers, filters and exits but lost its stop mode, timeframes, pairs and window, so
the backtest re-ran a different strategy (broker stops, every pair and timeframe, all history) under the same name.
**Fix:** Strategy has an optional `pairs` list and a `found` record (window start, design/test cutoff, end, stop
mode, the finder's own design/test/validation numbers); the finder saves `timeframes`, `pairs`, `exits.stop_mode`
and `found`. The backtest has "Run on: as found (default) / everywhere" and a "When it was found" table: before the
window, design, validation, test, since found, with "Finder said" alongside (red if they ever disagree).
`tests/test_found_scope.py` (backtest add-on) checks the backtest gives the finder's exact trades and R, broker and mid.
Also: finder times are now forced to nanoseconds (pandas 3 can hold microseconds; windows and cutoffs would break).
Existing finds: stop modes restored from their descriptions (backup in strategies.bak-20261128-2328); their pairs and
timeframes weren't recorded, so re-run the finder to get finds with full scope.

## Kept #77 fixed (2026-11-29, uncommitted): Stop works at every stage

Stop used to be checked only after a trigger had finished a whole timeframe on every pair (minutes on 15m with
every exit signal), and never during the history load ("Starting: loading the full history"). Now it's checked
before every pair, both while loading (stop only; pausing there would hold the lock backtests need) and while
caching. A half-done load keeps nothing. Stopped before anything was cached: the panel says so instead of going
quietly back to idle. The button shows "Stopping…". Progress now names the pair ("EURUSD, 3 of 28"): a start on
Kept #76. Tests: `tests/test_stop_quickly.py` in the add-on (stop heard within 2-3 s with a slow load and cache).

## Kept #80 fixed (2026-11-29, uncommitted): exit not shown, "(copy)" names

- Condition boxes described the dialog's DEFAULT choice (RSI(14) crosses below 30) until opened, not the saved
  value, so a strategy could look like it had a different (or no) exit. Closed, they now check and describe the
  saved text.
- The exit-signal box hid chart patterns, so a finder's pattern exit (e.g. Bat(3).bear) couldn't be shown or edited
  and "Use" would quietly replace it. Patterns are allowed there now (the engine always accepted them).
- "(copy)" was added on every "keep both" save, even with a free id; the finder's Save always asks to keep both.
  Only a real clash adds it now (test in test_strategy_store). Existing names fixed (Amber Willow, Crimson Canyon,
  Iron Robin, Swift Beacon; backup strategies.bak-20261129-0131-names).

## Kept #78 built (2026-11-29, uncommitted): cached history between searches, 4 workers

- **Trigger cache** (add-on `trigger_cache.py`): each cached trigger is saved to `<cache>\finder\triggers` (C:, the
  M.2), keyed by the trigger, timeframes, pairs, exits, filters, exit signals, stop mode, a hash of the candles and
  spreads, and a hash of the engine/finder code. A hit is exactly what caching again would give; any change misses
  (safe, just slower). The window and search settings (filters per candidate, algorithm, budget) don't affect it.
  Oldest files go past 4 GB.
- **History snapshot**: searches within 24 h use the same candles (only those closed by the snapshot time) and
  spreads, so new 15-minute candles don't invalidate the cache. "Reuse saved history" unticked = newest data.
  A resumed search uses exactly the snapshot it started on; tuning uses it too.
- **Workers** (default 4, 1-16): processes caching whole triggers side by side; stop and pause reach them before
  every pair (as #77). The launcher (`launcher.pyw` and its template) now has the `__main__` guard: without it each
  worker process on Windows would have started another server.
- **Measured on the real data** (28 pairs, 1h, 10 standard triggers with exit signals): 1 worker 93.9 s, 4 workers
  34.3 s (2.7x), again from the cache 0.3 s; cache 75 MB.
- Tests: `tests/test_trigger_cache.py` (hits identical to a fresh cache, misses on changed data/spreads/exits,
  workers identical to one, trimming, snapshot reuse, stop with workers).

## Kept #79 and #89 built (2026-11-29, uncommitted)

- **#79 more results, sortable:** "Show" 10 / 30 (default) / 100 / 200 (every find the search keeps). Click any
  heading to sort (name, design, validation, test, DSR, won, drawdown; "#" = the finder's order). Sorting by test
  shows a warning: choosing finds by the test column turns it into design data. Test: `test_more_results.py`.
- **#89 index and created date:** the store sets `index` (next number) and `created` on a strategy's first save and
  keeps them on every later save; callers can't set them (import or duplicate = a new number). Older files were
  numbered once, oldest file first, with the file's time as created. Your strategies are listed newest first with
  their number; the form shows "Strategy #N · created ... · runs on <pairs> · <timeframes> only · found by the
  finder <date>" (read-only), so a find's scope from #81 is visible.

## Kept #83 answered (2026-11-29): what the track record records

Already as Edward wants: the live log (`signals.sqlite`) only records strategies that are SAVED and switched to
"Run live" (`StrategyStore.live()` = the built-ins core + patterns, plus enabled user strategies); finder results
are never logged. On 2026-11-29 it held core 1,233 and patterns 284 live signals, none from finds. Each row carries
its strategy id; since #81 a live find logs only on its own pairs and timeframes.
**Suggested (not built):** the log keys on the strategy id, so editing a live strategy's rules under the same id
mixes two versions in one track record. Fix: a rules hash per row (like code_version), and the track record splits
by it; or saving changed rules of a live strategy asks "new version?".

## Kept #88 and #86 built (2026-11-29, uncommitted)

- **#88 tooltips:** every indicator and pattern setting has a plain-words explanation (`engine/param_help.py`:
  a meaning per setting name plus per-indicator overrides where the same name means something else, e.g. `keep` in
  Smooth vs the divergences), served with `/api/indicators` and shown as a "?" tooltip with its default in the
  condition dialog. `tests/test_param_help.py` fails if any of the 71 indicators' settings lacks one, or an
  override names a setting that doesn't exist.
- **#86 tuning in the backtester:** "Tune" under a saved strategy's backtest (add-on `tune_saved.py`, routes
  `/api/plugins/backtest/tune` + `/tune/status`). A find is tuned on the split it was found with (its `found`
  record), so its test stays unseen; a hand-made strategy uses the older 70%. Needs 20+ design trades (fewer is
  mostly fitting noise; it says so). Several triggers set to "any one" are refused (the tuner treats triggers as
  AND). The result is a "(tuned)" copy to save (off); the original never changes. The panel shows design before ->
  after, test, and the one-step-away average (flat hill vs sharp peak). The finder's results say "save to tune"
  instead of their own Tune button. Finds now also record the min_trades they were searched with.

## Kept #82 built (2026-11-29, uncommitted): heat maps by instrument x timeframe

At the top of a backtest: a table of every instrument x timeframe, plus an "All instruments" row and an "All" column,
with tabs Per trade / Total R / Win rate / Trades. R is diverging (blue gain, red loss, grey nothing; validated with
the dataviz checks in light and dark, cell text >= 4.5:1), counts and rates one blue hue; scaled to the 90th
percentile so one extreme cell doesn't wash the rest out. Cells under 10 trades are faint. Every cell prints its
value and has a tooltip; clicking one backtests just that instrument / timeframe (the map always shows the whole
strategy). A note warns that picking cells from it is choosing on the same data. Backend: `result_grid` in the
add-on's service.py, tested to add up across rows and columns.
On the real data: Swift Beacon everywhere = 3,208 trades at -0.05R (15m/1h lose, 4h +0.03, D +0.09); Iron Robin's
72 cells are all under 10 trades (all faint: too little to judge).
Also found: `serve --no-refresh` loads no candles at all (0 pairs), so it can't be used as an offline preview;
it should load the cache and only skip downloading.
**Kept #76 built (2026-11-29):** the finder's progress shows memory (now and peak, the search and its workers
added up), CPU (% of the whole machine) and the PC's free memory, turning red under 2 GB free with a hint. Standard
library only (add-on `resources.py`: the Windows API through ctypes; /proc or `resource` elsewhere); each worker
reports itself with its progress messages. Tested with 2 workers (3+ processes counted).

**Kept #85 checked (2026-11-29): the lead-lag numbers are lagged CROSS-correlations.** `correlations.lead_lag`
computes corr(A's return k candles ago, B's return now) for every ordered pair A != B and k = 1..3 on log returns:
a cross-correlation function at several lags, not autocorrelation (a pair with itself is skipped). "Notable" uses a
Bonferroni-corrected line over 28 x 27 x 3 tests. Correct as it stands. Two possible additions (not built):
each pair's OWN lags (autocorrelation, with a Ljung-Box test: momentum vs mean reversion per pair), and a joint view
(several leaders at once: a VAR / Granger test) instead of one pair at a time.

**Kept #92 built (2026-11-29): moving-average fan-outs, and WMA.** New indicators: `WMA(n)` (weights n..1,
vectorised sliding-window dot product) and `Fan(kind, fast, mid, slow, n)`: bull = 1 while close > fast > mid >
slow, bear the mirror; kind 0 SMA / 1 EMA / 2 WMA; width_bull / width_bear = fast-to-slow gap in ATR while it holds.
The finder gets a handful of combinations (EMA 20/50/200, SMA 20/50/200, EMA 8/21/55, WMA 10/30/100): triggers =
the fan forming (`.bull crosses_above 0.5`), filters = in place (`.bull above 0.5`), exits = the opposite fan
forming (available, as asked, though probably weak). WMA gets the usual price-line trigger/exit/filters. Tooltips
for every Fan setting. Tests: `tests/test_fan.py` (weights, all three MA kinds, no look-ahead, fires once when
formed, bad settings refused). `test_tuning` now picks a find with a tunable trigger (the new filters changed
which find ranks first, and FibPivots().p has no setting).

**Kept #91 built (2026-11-29): candlestick patterns** (`engine/candles.py`, vectorised, sizes in ATR, causal):
Engulfing, PinBar (hammer / shooting star), Star (morning / evening), Soldiers (three white soldiers / black
crows), Marubozu, InsideBreak (inside bar, then the first close beyond the mother bar). Each has bull / bear = 1 on
the completing candle; reversal ones need a prior move (`trend` candles, 0 = off); `keep` holds an event N
candles so a higher-timeframe FILTER reads "in the last N candles". In the finder: triggers (`.bull above 0`),
exits (the opposite one), and filters with keep 5 on the same and next timeframe. Tooltips for every setting.
Tests: `tests/test_candles.py` (hand-built candles for each pattern fire exactly on the completing candle; the
trend check; keep; no look-ahead; panels).

**Kept #95 built (2026-11-29): near-duplicate triggers and filters dropped before the search** (add-on
`dedupe.py`). Triggers alike = Jaccard overlap of the candles they fire on; filters alike = Jaccard overlap of the
trigger candles they let through (first version used "share of candles they agree on", which two rarely-true
filters win by both being false: on the real data it called "three soldiers in the last 5 candles" 98% like
"close above EMA(200) daily"). The earlier one is kept, every drop is reported (results: "Dropped N of M
triggers..."), measured on DESIGN data only (a test scrambles the test part and checks nothing changes). Setting
"Drop duplicates": 97% default, 100 = exact only, 0 = off. Real data, 1h, every trigger x every filter: exact
duplicates alone = MACD line>signal vs hist>0 (identical maths), Pivots / FibPivots / Pivots() p (the same line),
Bollinger mid = SMA(20), Keltner mid = EMA(20): 198M combinations -> 164M (17% fewer, nothing lost). With the
Jaccard filter measure, 97% drops exactly those (no false matches); 90% gives 23% fewer (similar MAs merge).

**Bug found by it and fixed: higher-timeframe filters on a search of fewer timeframes.** The finder resolved
'next' and fixed ('D') filter timeframes against the SEARCHED timeframes only, so a 1h-only search had every
'next' and 'D' filter as an all-false column: never passing, so no wrong finds, but every higher-timeframe filter
idea was silently missing from such searches. Now they resolve against every loaded timeframe, like the live
engine and the backtest. `tests/test_htf_filters.py`: they pass sometimes on a 1h-only search (the old line gives
exactly 0) and the finder's trades equal the saved strategy's backtest.
Also seen: with ~1 year of candles, long daily filters (EMA(200) on D) are NaN for most of the history and so
rarely pass: another reason for "more history" (next on the list).

**Kept #94 built (2026-11-29): your own indicator selection for the finder.** Triggers, filters and exit signals
each get "my selection" next to the built-in sets. The editor (web `SelectionEditor.tsx`) lists lines built with
the usual condition dialog (any indicator, any settings, the same one several times), filters with their
timeframe (same / next / next2 / a fixed one); "+ the standard list / every indicator ..." adds a copy of a
built-in set to start from; kept in the browser between visits. Server side (`finder.custom_lists`): every line is
parsed by the engine (a bad one is refused at start with the line named), repeats dropped, trigger style inferred
(buys on a fall = reversal), at most 200 per list; `/api/plugins/backtest/finder/sets` serves the built-in sets.
Works with the cache, workers, dedupe and pause/resume. Tests: `tests/test_custom_selection.py`.

**Kept #75 (2026-11-29): volume indicators built; OANDA checked for stocks.** The candles already carry OANDA's
volume (TICK volume: price changes per candle, FX has no exchange volume), summed on resampling. New: MFI(14)
(volume-weighted RSI), CMF(20) (Chaikin money flow, -1..1), OBVSlope(20) (OBV vs its EMA in SDs), VWAP(20)
(rolling), VolRatio(20) (volume / the average of the 20 before: a breakout-on-volume filter, the same for sells).
The finder gets their triggers / exits / filters (VolRatio above 1.5 as a filter). Tests: `tests/test_volume.py`
(ranges, VWAP maths, VolRatio uses only earlier candles, no look-ahead, volume summed on resampling); the MFI's
first value came one candle early (the first candle has no previous price) and was fixed.
**OANDA has no single stocks** (Edward's account, 2026-11-29: 68 currencies, 21 metals, 34 CFDs = indices such as
US SPX 500 / Nas 100 / UK 100 / Germany 30 / Japan 225, commodities and bonds). Open (Edward's call): add the
indices / commodities from OANDA now, and which source for single shares (IG share CFDs, or a data source such as
Alpha Vantage, already connected to Claude).

**Why the finder took so long to start (Edward, 2026-11-29: "a file read or a large database migration?").**
Measured on the real data: reading the 28 candle files 0.2 s, resampling 0.8 s, spreads from the signal log
(SQLite) 0.1 s; caching triggers 11 s each on 1h and 68 s each on 15m+1h+4h. Profiling one 15m trigger (99 s):
the SRZone filter 71 s, CCI 11 s, Aroon 6 s, exit masks 20 s (first trigger only), the 18,664 trades under every
exit just 1.8 s. The cause: each trigger built its own Evaluators, so every FILTER indicator (which doesn't depend
on the trigger) was worked out again for every trigger. Fixed: one Evaluator per pair and timeframe for the whole
search (ctx["evaluators"]); Aroon and CCI now do every window at once with numpy (identical results, ties and gaps
included: tests/test_fast_indicators.py, against the old versions). 10 triggers: 1h 110 s -> 35 s, 15m+1h+4h
685 s -> 171 s, on one worker; plus #78's 4 workers and disk cache (a rerun 0.3 s).
Still the slowest: support_resistance (about 2.5 s per pair on 15m, now once per search, not per trigger); next
candidate for speeding up.

**Checked in Chrome after the restart (2026-11-29):** strategies numbered newest first, no "(copy)" (#89, #80);
Bold Fox's Bat exit and mid stop mode show (#80); Run on: as found, Tune (#81, #86); heat map on Bold Fox (#82:
-0.29R overall, 15m red, 1h +0.25 but mostly faint cells). A 1h search, 10 standard triggers x 143 filters: caching
in under 40 s with 4 workers, progress naming each worker's pair, memory / CPU / free RAM (#78, #76, #77); 30 finds,
sortable, the warning when sorting by test (#79); "Dropped 0 of 10 triggers and 6 of 143 filters" (#95); "save to
tune" (#86); Search again: done in under 3 s from the saved history (#78). All 30 finds DSR 0%, design/test
correlation 0.098: nothing real on 1h with the standard triggers, which the board says plainly.
Seen: the FIRST backtest of a heavy saved strategy (Bold Fox: Bat harmonics, Fourier smoothing) took about 2
minutes: the backtest path doesn't share indicators the way the finder now does. Next speed-up candidate.

Repaired: tonight's fixes had touched the strategy files, so #89's "created" (from the file time) was wrong for
several; renumbered from the first backup's file times (Patient Sparrow #1 ... Swift Beacon #6, Iron Robin #7).

## Candlestick study (2026-11-29, `scripts/candle_study.py`)

Edward: "a selection of candlestick patterns might make good triggers". The six (#91) tested on 28 pairs, one year
(2025-11-23 to 2026-11-27), 1h / 4h / D, moves over the next 1 / 5 / 10 candles IN THE PATTERN'S DIRECTION, in
ATR, against every candle as the baseline (108 tests). First run was wrong: pandas 3's stack() keeps empty cells, so
every pattern had 176,736 "signals" and huge t-values; fixed with dropna (the boards' own code checked: unaffected).
- 20 of 108 tests |t| > 2 (luck: ~5), only 4 |t| > 3. Averaged over timeframes and horizons every pattern is
  within +-0.05 ATR of nothing: not good triggers on their own.
- Strongest: 4h InsideBreak bull, next candle +0.065 ATR, t 4.6, hit 52.9% vs 50.8% (about the size of costs;
  the bear side doesn't match). Daily bullish Engulfing +0.31 / +0.40 ATR over 5 / 10 days, t ~3, but only ~220
  signals: a candidate higher-timeframe FILTER (keep = 5).
- Some 1h "reversal" patterns go the other way: after a 1h shooting star (PinBar bear) price rose over the next
  5-10 candles (-0.07 / -0.11 ATR, t ~ -3); 1h engulfings did the opposite of their name over the next candle.
  Short term they may mark exhaustion, not a turn: worth testing FADED.
- Re-run with more history and walk-forward before trusting any of it (one year, 108 tests).

## Still to do (updated 2026-11-29)

### Done
- ✓ v0.1-v0.3: strength heatmap, signals, charts, track records, chart patterns with quality metrics
- ✓ v0.4 news: Market Mood Board news, economic calendar, NewsMood / Event filters, news lines on charts
- ✓ v0.5 strategy builder; v0.6 backtests, finder and stop modes (paid add-on)
- ✓ Real bid/ask candles, spread profile, SpreadATR filter
- ✓ Exit signals, pivots, ICT concepts (FVG, sweeps, BOS, order blocks), Fourier cycle (Kept #8, #15)
- ✓ Correlations and lead-lag up to 10 lags (Kept #8)
- ✓ Backtest metrics (~35: CAGR, Sharpe, Sortino, Calmar, SQN, Kelly, t-test, alpha/beta vs buy and hold...)
  and winning/losing over time (equity + drawdown, R per month, rolling win rate and R per trade)
- ✓ NewsClusters filter (Market Mood Board v0.5): consensus (how one-sided the last few hours of news are, 0..1,
  same for buys and sells) and stories (distinct, last 24 h). NewsMood stays. Charts show one marker per story
  (copies across sources folded in, "N sources" in the hover). Not testable yet: news is dense only from Nov 2026
- ✓ Match (AIR's MatchPattern, Kept #22, `engine/analogs.py`): the 20 past stretches most like the last 10 moves
  (volatility-scaled), from a rolling haystack of the last 500 candles whose next 5 candles had already happened,
  so no match can be itself; bias / move / error. Passes the look-ahead test. Real data (28 pairs, 1 year): no
  edge, |bias| >= 0.4 right 50-52% at 15m/1h/4h. Speed: 29 s for all pairs on 15m
- ✓ Smooth / SmoothSlope (Fourier denoise, Kept #27): each trailing window mirrored, only the 4 slowest waves kept;
  value, slope and curve (in typical one-candle moves; usually ~0.04, steepest tenth above 0.1). Real data: steep
  slopes right 48.5-48.7% over the next 5 candles at 1h/4h (+0.4 to +0.7 bp): a description of trend, not a forecast
- ✓ More pivots: PivotsW and PivotsM (previous week / month), Camarilla (R1-R4/S1-S4) and FibPivots (daily)
- ✓ Support and resistance (SR: the nearest zone below / above as prices; SRZone: distance in ATR and strength):
  confirmed swing highs/lows of the last 300 candles (only from the candle that confirms each), merged within
  0.25 ATR, at least 2 swings; a broken resistance becomes support by itself. Recomputed only when a swing
  arrives or ages out. `scripts/sr_study.py`-style check (28 pairs, 1 year): after a touch, zones held (1 ATR away
  before a close 0.5 ATR through) 46.3% (1h) / 46.9% (4h) vs 45.5% / 46.5% for made-up levels at the same
  distances: no better than random (z 1.2 / 0.3); 3+ swing zones no better either. A first, unfair baseline
  (made-up levels under the candle's low) had zones looking WORSE than random (z -5.2)
- ✓ Charts and signals open in 2-3.5 s again (were 17-20 s): the wait was Market Mood Board's sentiment call, now
  windowed; the chart itself takes 0.5 s and news is kept 10 minutes per pair
- ✓ Data feeds card (`/api/feeds`, `feeds.py`): for every outside-data filter, how much of the week is filled
  in, how many pairs have a value now, latest values per pair; partial fields (books, commodity links) only
  flag pairs that lost data. Found on day one: Market Mood Board timeouts after the backfill, and failed
  fetches cached for 10 minutes (now retried after 60 s)
- ✓ `news-reaction` study (`reactions.py`, Kept #38): how each currency's index moved after strong stories.
  First run (2026-11-24, 1,192 strong live stories over a month, each currency's index vs the other seven,
  clock from 15 min after the story): 1 h -0.02 bp (t -0.09), 4 h +0.26 bp (t 0.53), 1 day +2.0 bp (t 1.74)
  against typical moves of 2.8 / 5.7 / 15.9 bp. No reaction within hours; a weak, not significant hint at a
  day. |score| >= 0.8 is no better. Re-run as the news history grows
- ✓ NewsVolume filter: news flow vs usual (Kept #37). Also fixed: USD news timed out (history took 5.8 s against a
  5 s timeout), so NewsMood and NewsClusters were silently missing on every USD pair; timeout now 30 s
- ✓ RiskMood filter: Market Mood Board's risk on / risk off gauge, the same for every pair (Kept #20)
- ✓ Batch 2: COT, Retail (order/position books, Kept #30), RateDiff and Commodity filters
- ✓ Housekeeping (Kept #28): the old build folder (with an fxboard copy) and the FXBoard data folder removed
- ✓ Crowd filter (2026-11-25): IG and Myfxbook retail positioning from Market Mood Board (ig / myfxbook / both,
  stale after 2 h). No readings until Edward's accounts are in MMB Setup
- ✓ `between` condition (Kept #53), with tuning of both bounds and the condition dialog option
- ✓ Divergences (Kept #51): RSI, MACD line, MACD histogram, Stochastic, CCI; regular + hidden; `keep` for filters;
  lines on charts with the oscillator panel
- ✓ Bounces, breakouts, retests, fakeouts (Kept #52) at SR zones, daily and weekly pivots; break margin 0.5 ATR;
  the SR rule that could never fire fixed
- ✓ Customer wiki frame (Kept #55) in `wiki/`, first guide (divergences, bounces, breakouts)

- ✓ Finder v2 (2026-11-25): window, up to 3 AND triggers and 6 filters, exit signals with/without/both, stop
  mode, grid search, pause/resume/stop, 10 results with details; backtest trades table and stop mode; signal
  history with results; exit signal layout fixed (see "Finder v2" above)
- ✓ Finder v3 (2026-11-25): resume after a restart, choose pairs, best/worst pairs per find, parameter tuning,
  exit-signal trades counted (see "Finder v3")
- ✓ Finder v4 (2026-11-25, Edward): exit signals for every indicator, optional cuts, rank on average R / low
  end of the range / Sharpe / win rate, local search and a genetic algorithm next to random (details in the
  add-on's DESIGN.md). The finder dialog has Algorithm, exit set, Cuts on/off and Rank on controls
- ✓ Edward's UI review (changes-20261125.txt), 2026-11-25: "Instruments" in the top bar; Data feeds in a
  pop-up; Signals card with Latest / History tabs, Verdict / ATR / Score columns off, Stop loss / Take profit on,
  "completed candles" explained, Export / Import buttons with dialogs (last N days / newest N; import under a
  strategy name); strength filters name their method (RSI / Stochastic) and timeframe; Spreads by hour card
  dropped; correlations fetch every lag up to 10 when opened; Strategies dialog closes only from Close, Export /
  Import buttons, red Delete with confirm, padlocked backtest panel without the add-on; finder form as a table,
  max-combinations arrows fixed (min 0), % at the right of the bar, cuts only sort (badges), Tune per result,
  green Save, Stop-while-caching ranks the cached triggers, exit set default back to the 11; backtest: bad
  numbers coloured, taller drawdown / R-per-month panels, smoothed win rate vs 50% and overall, instrument /
  timeframe filters, Exit column (take profit / stop loss / exit signal / time limit), "Held" tooltip, Instrument
- ✓ Finder pause survives a restart (Finder v3: the cache saved to disk)
- ✓ Kept #81: the finder and the backtest agree: finds keep their pairs, timeframes, stop mode and dates;
  backtest "as found" / "everywhere"; "When it was found" table with the finder's numbers alongside
- ✓ Kept #77: Stop works at every stage; #80: the Bat exit shows, no more "(copy)" names
- ✓ Kept #78: 4 workers and a disk cache of triggers (a rerun 0.3 s); #76: memory / CPU / free RAM in the progress
- ✓ Kept #79: up to 200 results, sortable; #89: strategy numbers and created dates
- ✓ Kept #86: Tune in the backtester; #82: heat maps by instrument x timeframe; #88: a tooltip for every setting
- ✓ Kept #92: MA fan-outs + WMA; #91: six candlestick patterns; #75 (part): five volume indicators
- ✓ Kept #95: near-duplicate indicators dropped before a search; #94: your own indicator selection
- ✓ Kept #83: track record checked (only saved strategies on "Run live"); #85: lead-lag checked (correct)
- ✓ Higher-timeframe filters on searches of fewer timeframes (never passed before); filter indicators shared per
  search (1h 110 s -> 35 s; 15m+1h+4h 685 s -> 171 s); Aroon and CCI vectorised

### Not done yet
- (Updated 2026-11-29 evening.) DONE today: 5 years of history + board_days; Kept #90 charts; #84 speed (track
  record, signal charts); #112 null test, #113 walk-forward, #114 cost check, #121 history cache (add-on).
- Edward: first small 5-year search of his own (Kept #123); look over the null test / walk-forward results
- Experiments still open: #115 carry + momentum baseline, #116 news shocks / releases / positioning extremes,
  #117 regime conditioning, #120 candlestick follow-up (daily Engulfing filter, 4h InsideBreak, fading 1h)
- Speed: a heavy-indicator cache for the backtester and tuning (Bold Fox's first backtest 2 min; support_resistance
  ~2.5 s a pair on 15m); the signal history card's results (~5 s the first time)
- Waiting on Edward (on the Questions card): #93 exit filters (Q1), #75 single-shares source (Q2)
- Kept #87: noise test for robustness (parked)
- Suggested (not built): the signal log keys on the strategy id; editing a live strategy's rules mixes two
  versions in one track record
- PARKED with the chart overhaul (Edward): busy default chart, pattern labels near their pattern, BID / ASK as a
  switchable view (TradingView-style indicators done 1 Dec, Kept #201; clearer panels #90; speed #84);
  "Entry price" column (parked by Edward)
- Finder exits: trailing stops and time exits (close after N candles) as more exit choices
- Finder: news, Event, COT/Retail/RateDiff/Commodity filters (exit signals done); track record split by news
- Retail and COT studies on longer history (daily candles back to 2021)
- Open questions above: FCA position, OANDA terms, partial-candle exits, desktop packaging
- PARKED (Edward, 2026-11-24): portfolio weights across strategies and one trade per group of correlated pairs
  (Kept #19). Probably a separate tool, most useful once stocks come into MarketStrategyBoard
- v1.0: packaging for Gumroad (installer; Kept #21 on C++ vs packaging)

## 5 years of history, board_days, and the rename (2026-11-29 evening, Edward)

- **More history (done):** `history_days = 1826` in settings.toml. `CandleCache.update` now also fetches OLDER
  candles when the cache starts later than wanted (more than `OLDER_SLACK` = 4 days, for weekends/holidays), once
  per run and pair, so a provider without that much history isn't asked every refresh. Commodities the same. All
  28 pairs now start 2021-11-29 (EURUSD 124,501 15m candles, no gaps over a weekend, bid/ask on every candle;
  165 MB on disk). Test: `tests/test_data.py::test_raising_history_days_fetches_the_older_candles`.
- **`board_days` (new, default 365):** the live board loads only the last year (`state.candles`), so it stays as
  quick as before; `state.history_candles` holds everything kept, and the backtest add-on uses that.
- **Finder memory** follows the backtest window, and its workers share read-only data: see the add-on's DESIGN.md
  ("Shared read-only data, search workers, memory follows the window").
- **Renamed to MarketStrategyBoard (Kept #23 done):** package `marketstrategyboard`, plug-in group
  `marketstrategyboard.plugins`, `MARKETSTRATEGYBOARD_SETTINGS` / `MARKETSTRATEGYBOARD_BACKTEST_DEV_KEY`, data folder
  `%LOCALAPPDATA%\MarketStrategyBoard` (moved, not re-downloaded), Startup shortcut `MarketStrategyBoard.lnk`
  (re-made with `service install --dev-key`), GitHub `eddykent/MarketStrategyBoard` (renamed; old URLs redirect).
- **Moved:** this repo, the add-on, Market Mood Board, MarketRobotBoard and the Boards Wiki now live in
  `Documents\MarketBoards`. After a move, reinstall the editable packages into the venv
  (`python -m pip install --no-deps --no-build-isolation -e . -e ..\MarketStrategyBoard-backtest`).
- Tests after the rename: 1034 here, 142 add-on, 223 Market Mood Board, 97 MyNotesBoard, all passing. Committed
  8b3fca4.


## Kept #90 charts and #84 speed (2026-11-29 evening)

- **#90:** the pair chart has **Pattern size** (swing `order` of the chosen patterns: as set / 5 / 10 / 15 / 25,
  default 10; API `pattern_order`, only for patterns picked on the pair chart, never a signal's own); every panel
  has its own key inside its top-left corner (Plotly multiple legends), line colours restart per panel; panels are
  framed and 34 px apart (was 14). Still one shared x axis, so pan/zoom stay in sync. Test:
  `test_pattern_size_widens_the_patterns_drawn`.
- **#84, measured:** startup to first refresh 9 s (fine); pair chart 0.1 s (fine). The slow parts were (1) the
  track-record card: 72 s on 5 years, recomputed after every 15-minute refresh; (2) a signal chart waiting ~1-2 s
  for Market Mood Board's headlines the first time each pair opened. Fixed: the add-on's track record (coin flip
  sampled, answers kept across refreshes, warmed at startup; see its DESIGN.md) and Market Mood Board's
  `/api/sentiment` (0.1-0.5 s); the board now fetches every pair's news in the background after each refresh
  (`AppState._warm_news`). After a restart: track record 0.02 s, signal chart 0.09 s. Not touched: the signal
  history card's results (~5 s first time).


## Attention and research-data filters (Kept #126 / #127, built 2026-11-30)

Market Mood Board's new data on the candles (`news.py`, each value counted from Market Mood Board's `available_at`),
and four filters (`registry.py`), searched by the finder (add-on `catalogue.py` FILTER_OVERRIDES: these feeds have
years of history, unlike news mood):

| Filter | Columns | What |
|---|---|---|
| `Attention.trends` / `.wiki` | `news_attention`, `news_wiki` | searches / page views now over usual (1 = normal), the busier of the pair's two currencies |
| `MacroRisk.vix / credit / stress / geopolitical / uncertainty` | `news_vix` ... `news_epu` | trailing 1-year percentile (0-100), market-wide; GPR and US EPU as a 7-day average first (single days jump: EPU 69 then 541 on 28-29 Nov) |
| `YieldCurve` | `news_curve` | US 10y - 2y, % |
| `YieldDiff` | `news_yield_diff` | base 10-year yield - quote's, % (monthly, ~6 weeks late): slow carry, mirrored for sells |

- Finder filter set "all" now tries: Attention trends/wiki below/above 1.5; MacroRisk.vix below/above 80, credit,
  stress, geopolitical, uncertainty below 80; YieldCurve above/below 0; YieldDiff above 0 / above 1 (each on the
  same timeframe and the next one up: 28 entries).
- Missing data passes (as for every feed): before a series' history starts, the filter doesn't block.
- Found while wiring it: Market Mood Board's card showed values before their `available_at` (no as_of = all
  points); fixed there (no as_of = now), so the card and the filters always agree.
- First values (30 Nov): VIX 88th, credit 98th, stress 100th, geopolitical 16th, US uncertainty (7-day) 1st,
  curve +0.25%. Google attention fills once its cool-down ends (18:32 UTC 30 Nov).
- Not yet tested in a search: run the finder with filter set "all" (walk-forward + null test) before trusting any.

## Post-rate-decision drift filters (Kept #146, built 2026-11-30)

Edward: PEAD-like filters for currencies. The surprise in a central bank decision comes from the market itself, since
free consensus forecasts don't exist: the pair's move in the first hour after the decision.

- `news.py`: `NewsClient.decisions(currency)` (Market Mood Board `/api/decisions`, holds included) and
  `pair_decisions(pair, closes)`; `decision_moves()` measures each decision: log move from the last close at or before
  T to the last close at or before T + 1 h, over the std of hourly log moves in the 20 days before T (closed-market
  hours dropped). `decision_columns()` attaches, from T + 1 h (when the move is known) for 90 days:
  `news_cb_move` (z, + = pair rose), `news_cb_change` (base change minus quote change, points), `news_cb_days`.
- Filters: `RateDecision` (oscillator, outputs move / change; sells mirror) and `SinceDecision` (neutral, days).
  e.g. drift: `RateDecision.move above 2` and `SinceDecision below 5`; fade: `RateDecision.move below -2` on buys.
- `resample.AGG`: last (known at the bar's close). `feeds.FIELDS` / `EVERY_PAIR` list them.
- Tests: `test_news.py` (the move is only known after the hour; later candles can't change it; stale after 90 days;
  the quote bank's change is signed for the pair), `test_conditions.py` (both filters compute). 1076 passed.
- Live on 2026-11-30: all 28 pairs filled; latest decisions 25-34 days old; biggest first-hour move -12.3 (RBNZ 28 Oct).
- BoJ's time isn't fixed: its decision time is the biggest 15m bar 02:00-05:45 UTC that day (from the date check), so
  its move starts at the reaction. Fine for drift; don't read BoJ's move size as comparable to the others'.

## Instruments beyond FX: step 1 of stocks (Kept #152, built 2026-11-30)

`markets.py` now has an `Instrument` table: the 28 pairs plus SPX500, NAS100, US30, UK100, DE30, JP225, AU200,
XAUUSD, XAGUSD, BCOUSD, WTIUSD (all with 5 years of 15m bid/ask at OANDA on this account; DE40 is still DE30 there).
The code keeps saying "pair" for any symbol. Per instrument: OANDA name, price currency (sizing), home currency (news,
calendar, decisions), pip/point, lot (FX 100,000; CFDs 1) and a typical spread (OANDA's median, for the add-on's
assumed spread).

- `instruments(settings)`: the 28 pairs + the extras in `[data] instruments = [...]`; default every extra with OANDA,
  none with CSV (sample data). `load_all` also loads any extra whose cache file exists.
- FX-only (empty for indices/metals): currency strength (`currency_strength` drops non-pairs; `strength_gap` is NaN),
  reactions, OANDA books, commodity link, news mood/clusters/volume, COT, carry, crowd, attention, yield spread.
  `feeds.FX_ONLY` keeps the health panel from calling them patchy.
- Filled for all: market-wide research (VIX...), risk mood, the home currency's calendar (`/api/calendar?currency=`)
  and rate decisions (`exposures()`: a pair = base +, quote -; others = home +; the move is measured on the
  instrument itself).
- Risk: `pip_value_per_lot` uses the instrument's lot and price currency (one S&P point for one unit = $1).
- Add-on: the finder takes any instrument (`pairs` option, presets list loaded instruments with names); track record's
  `assumed_spread` uses the instrument's typical spread.
- Web: `instruments.ts` `label()` ("S&P 500", "EUR/USD") and `unit()` (pips / points).
- Bug found on the way: `NewsClient._http_get` sent list parameters as their Python repr; now `doseq=True`.
- Tests: `test_instruments.py` (table, which load, strength NaN, sizing from GBP, news for an index, a scan with an
  index). 1082 + add-on 161 passed. Live: 39 instruments loaded, all with VIX, risk, events, decisions.
- Next: step 2 individual shares (Kept #153), step 3 stock filters (Kept #154).

## Shares on a daily base (Kept #153, step 2 of stocks, 2026-11-30)

Edward: "daily will do for now. Stocks might be better for longer term anyway". Market Mood Board downloads daily
candles from IG for the stocks it follows (13 on 2026-11-30); `stocks.py` copies the FINISHED days (as_of = now) into
`<cache>/D/<TICKER>.parquet` each refresh and registers each as an `Instrument(kind="stock", base="D", scale=0.01)`.

- Index = the candle's open = when IG's day ended minus a day (London: midnight to midnight London; US "24 Hours":
  05:00 to 05:00 London), so `bar_close` = when it really ended. US Sunday-night candles fold into Monday.
- Prices in pence / cents: a point is 1p / 1c, `scale` 0.01 for sizing; spread = the median closing bid/ask gap.
- `markets.base_of(symbol, default)`; `board.by_base()` groups instruments by base and `scan_all()` scans each group
  on its own base with its own data_until (shares: D and W only). Used by the live board, forming patterns, the
  add-on's track records (`service`), the null test and the finder (its instrument list is now every timeframe's,
  not the first one's; a trigger runs on the timeframes the instrument has).
- News for shares attaches with a 1-day step; rate decisions use the decision DAY's move on daily candles
  (`_daily_decision_moves`: last close before T to the first close after, over 60 days of daily moves).
- Fixed on the way: signals on non-FX instruments got "currency strength" checks with no value, counted as FAILED
  (every index / share signal would have read "filters against"); empty checks are now left out.
- API: `/api/status` instruments carry their timeframes; the chart offers shares D and W and their names; asking for
  1h on a share says "use one of D, W". Live quotes skip shares (not on OANDA).
- Tests: `test_stocks.py` (Sunday fold, finished days only, registration and spreads, scan on D/W without strength
  checks, sizing in cents/pence, decision-day move). 1087 + add-on 161 passed. Live: 52 instruments.
- Next: step 3, stock filters (Kept #154): PEAD (#145), relative strength vs the index, IG sentiment for shares.

## Stock filters (Kept #154, started 2026-11-30)

- **RelStrength(n)** (oscillator, default n 20): a share's % move over n candles minus its home index's (S&P 500 for
  US shares, FTSE 100 for London). `stocks.attach_index` puts `ext_index` (log index price) on each share's daily
  candles: the index's last 15m close at or before the share's daily close, never later. Ignored for anything without
  an index. Finder catalogue: above 0, above 5, RelStrength(60) above 0, below -5. Live 30 Nov: RR +6.1 vs the FTSE,
  AAPL +7.2 vs the S&P over 20 days.
- **Crowd.ig for shares**: Market Mood Board now reads IG client sentiment for the followed shares too (IG market ids
  like "AAPL-US"); `news._attach_other` attaches it for shares. Readings only from 30 Nov (IG keeps no history), so
  it fills as new daily candles close after them. IG's clients are 84-97% long almost every share (Apple 56%): the
  level says little, its changes may say more.
- Share details (name, currency, spread) are saved in `<cache>/D/stocks.json`: a restart had compared London shares
  with the S&P 500 until Market Mood Board answered. Shares are copied from Market Mood Board on every refresh.
- Fragile test fixed: `test_tuning` compared filter text where parsing spells out default settings.
- Still to do in #154: PEAD (#145) needs Market Mood Board's earnings history (empty until #97 is confirmed fixed);
  post-forecast-revision drift is #155 (Alpha Vantage EARNINGS_ESTIMATES works on the free key).
- Tests: `test_stocks.py` (index read at the close and no later, RelStrength value, sentiment on a share, restart
  knows the currency). 1094 + add-on 161 + Market Mood Board 248 passed.

## Post-earnings drift (Kept #145, 2026-12-01)

- **Earnings(surprise, move)** (oscillator) and **SinceEarnings** (neutral), shares only, from Market Mood Board's new
  `/api/earnings` (Alpha Vantage, reported quarters). `news.earnings_columns` puts three columns on the share's daily
  candles: `news_eps_surprise` (EPS beat, % of the estimate, clipped to +-100: an estimate near $0 makes thousands of
  per cent), `news_eps_move` (report-day reaction: last close before to first close after, over the std of the 60
  days before, the same maths as a decision on daily candles) and `news_eps_days`. Empty after 100 days.
- **When a report counts:** 22:00 UTC on its report day, whatever Alpha Vantage's report_time says (it lists Apple as
  pre-market; Apple reports after the close). That still falls inside the report day's daily candle (US 05:00-05:00
  London, London midnight to midnight), so that candle's close is the first to see it and includes the reaction.
- Live, the actual EPS arrives when Market Mood Board next fetches that stock's history (the day after, 2 stocks a
  day), so the live filter is a day late; backtests use the true report time.
- Finder catalogue: surprise above 5 / below -5, move above 2 / below -2; SinceEarnings below 5 / below 20 / above 5.
- First look (AAPL 2024-26, AMD 2025-26 on IG's daily candles; 20 reports): 18 of 20 were beats, so the surprise sign
  hardly varies (companies guide analysts low). The reaction splits them better: up reactions +7.1% over the next
  20 days (n 8) against -0.8% after down reactions (n 12), with AAPL's any-day 20-day mean +1.6%. Far too few to
  trust; more after the IG back-fill (7 Dec) and the other 11 stocks' earnings arrive.
- Tests: `test_stocks.py` (counts from the report day's close and not before, clipped, stale after 100 days, the
  filters read it; empty offline), `test_conditions.py` fixture. 1106 + add-on 161 + Market Mood Board 249 passed.

## Post-forecast-revision drift (Kept #155, 2026-12-01)

- **Revisions** (oscillator, shares only): the analysts' consensus EPS for the next quarter to report, % change over
  ~30 days (clipped to +-50), from Market Mood Board's new `/api/revisions`. `news_eps_rev` on the share's daily
  candles, as of each point's `available_at`, empty 40 days after the last point (REV_STALE).
- Points come from Alpha Vantage's frozen per-quarter snapshots: 90/60/30/7 days before each report (see Market Mood
  Board's DESIGN), so a share has about three revision readings per quarter, back to ~2017.
- Finder catalogue: above 0, above 2, below -2.
- Data fills from 2 Dec: Market Mood Board reads 2 stocks' estimates a day (AAPL and AMD first), each weekly after.
- Tests: `test_stocks.py` (counts from available_at, expires after 40 days, the filter reads it), `test_conditions.py`
  fixture. 1111 + add-on 161 + Market Mood Board 252 passed.

## DataSurprise, short interest, LeadingDiff (Kept #149, #101, #59; 2026-12-01)

- **DataSurprise(z, move)** + **SinceData**: for anything with USD in it (pairs, US indices and shares via
  `exposures`). z = the release's surprise in standard deviations, each series made good-for-the-dollar
  (unemployment flipped) and averaged over the release, then signed for the pair; move = the first-hour move after
  it (daily candles: that day's), same maths as RateDecision (`decision_moves`). Counts from release + 1 hour, for
  30 days. History since 2020 from Market Mood Board's ALFRED rebuild.
- **ShortDays** (neutral) / **ShortChange** (oscillator): US shares, FINRA days to cover and % change in shares
  sold short, each report from ~2 weeks after its settlement date, stale after 35 days.
- **LeadingDiff**: pairs, base OECD leading indicator minus the quote's (EUR = Germany; NZD, CHF none). Since the
  afternoon of 1 Dec these are first prints as published (ALFRED), so no revised data leaks into backtests (it had
  the other sign for EURUSD in 15 of 89 months).
- Finder catalogue: DataSurprise.z above 1 / below -1, .move above 2 / below -2; SinceData below 0.25 / below 1 /
  above 1; ShortDays above 3 / above 5 / below 2; ShortChange below -10 / above 10; LeadingDiff above 0 / above 1.
- Tests: `test_news.py` (+2: signs for USDJPY / EURUSD / EURGBP, known after the first hour, stale; CLI base minus
  quote), `test_stocks.py` (+1 short interest), `test_conditions.py` fixtures.
- Live 1 Dec: LeadingDiff on 15 pairs (AUDUSD -0.98 = 99.97 - 100.96); ShortDays AAPL 2.8, AMD 1.0, AMZN 2.0
  (exactly FINRA's 13 Nov report). 1136 + add-on 161 + Market Mood Board 257 passed.
- **Event study, US data surprises (1 Dec):** 231 releases Nov 2021 - Nov 2026 (CPI, core CPI, PPI, payrolls,
  unemployment, JOLTS; first prints from ALFRED), USD basket of 7 majors, drift from release + 1 hour, placebo = the
  same time a week earlier. The surprise measure is real: first-hour USD moves 0.155% vs 0.073% placebo, 61% the way
  of the surprise, corr 0.33. NO reliable drift: following the surprise 10 days +0.20% (t 2.4) but the placebo shows
  the same (+0.15%, t 2.0; |z|>1 +0.46%, t 4.0): the dollar's own trend lining up with surprises (2022), not the
  release; overlapping 10-day windows inflate t too. Following the first hour: a slight 4h reversal (-0.03%, t -1.7),
  not significant; 2021-23 and 2024-26 alike. Same verdict as rate decisions: use DataSurprise / SinceData to stand
  aside or size down around releases, not as a drift signal. Script: scratchpad us_drift_study.py (not kept).

## Seasonality filters and chart-pattern families (Kept #161, #159; 2026-12-01)

- **Seasonal / SeasonalVol / Calendar** (`engine/seasonal.py`), from Edward's jot on time-series decomposition. Each
  value describes the NEXT candle's slot and is learned only from candles already closed, over the trailing
  `years` (2): Seasonal = the slot's (hour of the week; daily: day of the week) average candle return in t units;
  SeasonalVol = the slot's mean |move| over every slot's (1 = normal); Calendar.dom = the day of the month's daily
  return in t units (trailing 2 years, at least 15 obs), Calendar.month = the calendar month's (every earlier year).
  Weekly candles: NaN. Per-slot cumulative sums, 0.05 s for 125k candles.
- Why both: a first-half / second-half check on 5 years (EURUSD, USDJPY, GBPUSD) found volatility by hour very
  stable (busiest 12-15 UTC 3.7-4.9x the quietest; profile corr 0.95-0.99) and direction by hour a coin flip (same
  sign in 11-13 of 24 hours). EURUSD now: SeasonalVol ~1.5 for 12-15 UTC, ~0.5 for 21-22 UTC; Seasonal |t|>2 on 7.6%
  of candles (4.6% by chance alone). The finder's null test judges the direction part.
- Answer to the decomposition question: trend (SMA/EMA, Smooth) and cycles (Cycle, Fourier) were already filters;
  ARIMA on FX returns finds next to nothing; the error term's SIZE clusters (ATR, VolRatio), its direction doesn't.
- **Pattern families** (#159, `patterns.PATTERN_FAMILIES`): TrianglesWedges (5), Harmonics (6), OtherPatterns
  (triple tops/bottoms, head and shoulders, channels, rectangle, broadening: 6). Each fires when any member does,
  its searches run once. The finder's trigger catalogue uses the 3 families instead of the 17 single patterns
  (`catalogue.IN_A_FAMILY`), and so does the exit catalogue (17 -> 3 each); singles stay for charts and tuning.
- **Candlestick families** (Edward, 10 Dec 2026: "add all candlestick patterns into their own family to reduce the
  search space", "maybe make 2 families"): `candles.CANDLE_FAMILIES`, registry entries `ReversalCandles` (Engulfing,
  PinBar, Star; settings trend, keep, n; style reversal) and `MomentumCandles` (Soldiers, Marubozu, InsideBreak;
  keep, n). Each is the OR of its members at their default sizes. The finder's triggers, exits and filters use the
  two families instead of the six singles (filters `ReversalCandles(5,5).bull`, `MomentumCandles(5).bull`). With
  the 10 Dec search's settings: 1.19e12 -> 9.5e11 combinations (20% fewer). Singles stay for strategies, charts
  and tuning. Customer wiki: guides/patterns.md families table; reference regenerated.
- Calendar's finder exit: 'Calendar.dom crosses_below 0'. Help text for the new `years` setting.
- Tests: 1173 + add-on 161 + Market Mood Board 259 passed.
- Finder catalogue: Seasonal above 1 / above 2; SeasonalVol above 1 / above 1.5 / below 0.6; Calendar.dom above
  1.5, Calendar.month above 1.5.
- Tests: `test_seasonal.py` (a planted hour found for the candle before it, nothing from the future, day of the
  week on daily candles, turn of the month), `test_patterns.py` (each family = OR of its members; the catalogue has
  families, not singles), `test_conditions.py` (years of candles for seasonal filters).

## Charts: indicators in TradingView's style (Kept #201, 2026-12-01)

- `web/src/indicatorStyle.ts`: TradingView's default colours per indicator output (MACD blue / orange, RSI purple,
  Bollinger blue bands + orange basis, Ichimoku blue / dark red / green / red, DMI red / blue / orange, Aroon amber /
  sky...); anything not listed keeps the board's palette.
- Drawn as TradingView does: any `hist` output as BARS (MACD: growing above zero dark teal, shrinking pale teal,
  falling below zero red, recovering pale red); PSAR as dots, green under the candle, red over it; Supertrend green
  while under price, red while over; Bollinger / Keltner / Donchian shaded between upper and lower (mid, upper, lower
  drawn in that order so the lower fills to the upper); the Ichimoku cloud green where span A is above span B, red
  where below (hidden pairs that close to zero height, not gaps: gaps made the fill bridge across the chart); the
  usual zone shaded on oscillator panels (RSI 30-70; MFI, Stochastic, StochRSI 20-80; Williams %R -80..-20; CCI +-100).
- Unchanged on purpose: Ichimoku isn't shifted 26 candles forward (no future values on this board).
- Shared by the pair chart and the signal charts (chartFigure.buildFigure).

## Charts: calmer, labels on patterns, Mid / Bid / Ask (Kept #202, #203, 2026-12-01)

- #202: pattern labels sit on their pattern (centred over a bearish shape's top or under a bullish one's bottom, no
  arrow; hovering the label shows the quality); default chart EMA(50) + RSI(14) (Bollinger removed); the pair chart's
  signal triangles size 8 (a signal's own chart keeps 11 / 6); medium-impact news lines at 0.2 opacity.
- #203: `chart._columns` also returns `bid` / `ask` OHLC where the candles carry them; `PriceSwitch` (Mid / Bid / Ask,
  hidden without bid / ask, e.g. shares) on the pair chart and the signal charts, one stored choice for both;
  `withPrice` swaps the candles only (indicators, signals and patterns stay on the mid) and names them
  "EURUSD · ask" in the legend. Test: test_chart (bid / ask returned with quotes, mid only without).

## Still to do (updated 2026-11-30, evening)

- ~~PEAD (#145)~~ and ~~PFRD (#155)~~ built 2026-12-01. Next: an event study of both once more stocks' data is in.
  The #155 check, 1 Dec: each past quarter in
  EARNINGS_ESTIMATES is frozen at its report (AAPL's 2026-06-30 average 1.8924 = the earnings table's estimate) and
  keeps the average 7/30/60/90 days before, so pre-report revisions are back-testable to 2017 from ONE call per
  stock. Watch splits: AAPL's 2020-09-30 quarter shows 2.80 sixty days before and 0.70 after the 4:1 split.
- Kept #150: do OANDA's order and position books give past snapshots? If so, back-fill `book_retail`.
- Kept #123 / the long finder run: it was waiting on IG, which now works (30 Nov). First 5-year search, small.
- Kept #120: candlestick follow-ups (daily Engulfing as a filter, 4h InsideBreak).
- Shares, later: more stocks as Edward adds them in Market Mood Board (history fills within IG's weekly allowance);
  intraday shares would need a paid feed (no free bid/ask history).

## UI review (Kept #162, #172-#182, #194, 2026-12-01)

Every card checked in Chrome; one Kept item per issue, fixed and committed (7114202, 6eaed5a).
- #172 "Next scan" reads as a countdown (it looked like a clock time); #173 the Data feeds dialog opens straight on
  its contents (no second collapsed heading); #174 a missing space in the Strategies dialog
- #175 the chart picker says "Instrument" (it lists indices, metals, oil and shares too); #176 the signals count
  no longer reads "Showing 0 of 0" over forming patterns; #177 the signals table fits a laptop without sideways
  scrolling (Stop loss / Take profit were cut off)
- #178 high-impact news labels no longer clipped at the chart's top; #180 Plotly's toolbar no longer covers the legend
- #179 Signal History: cell padding, headers aligned with their cells, readable names (not BCOUSD), dates like 1 Dec
- #181 "Track record" shown once; the filters column no longer runs into Plan
- #182 Correlations full width, readable names (not XAUUSD / SPX500)
- #194 no private Kept numbers in filter descriptions or the null test heading (this board may ship)
- Then the chart overhaul from changes-20261125: #201, #202, #203 (sections above).

## Still to do (updated 2026-12-01)

- Event studies once the data is in: PEAD on 4+ stocks (first look, AAPL / AMD, 20 reports: up reactions +7.1% over
  the next 20 days vs -0.8% after down ones; too few to trust), PFRD (#155), DataSurprise drift.
- Kept #123: the long finder run: first 5-year search, small (1 trigger, 0-1 filters, 4h / D).
- Kept #144: stops and targets from indicators (to discuss; see the add-on's DESIGN).
- Kept #150: do OANDA's order and position books give past snapshots? If so, back-fill `book_retail`.
- Kept #120: candlestick follow-ups (daily Engulfing as a filter, 4h InsideBreak, fading 1h reversals).
- Kept #168: the customer wiki: what the board is and how to use every card, with examples (no internals).
- Kept #156: Edward goes through the boards and writes a changes document; Claude works through it.
- Shares, later: more stocks as Edward adds them in Market Mood Board; intraday shares would need a paid feed.
- ~~#145, #155, #149, #101, #59, #161, #159, #172-#182, #194, #201-#203~~ built 1 Dec.

## Shares: BAE Systems for Boeing; hourly shares possible (2026-12-01, late)

- Boeing's daily candles moved to `<cache>\D\archive\BA_BOEING.parquet` and its entry removed from `D\stocks.json`
  (backup beside it): "BA" now means BAE Systems (LSE) once Market Mood Board has its IG candles.
- Market Mood Board now follows 95 stocks; the shares here grow as their IG daily candles arrive (weeks: IG's history
  allowance resets weekly).
- Hourly US shares are possible with Alpha Vantage premium (bars to 2008, 15-minute delayed live): shares would need
  an hourly base (1h, 4h, D, W) like the FX pairs; spreads assumed from IG share spreads (no bid/ask in the bars).

## Still to do (updated 2026-12-01)

- Kept #214: hourly US shares (backfill asked, Q8): hourly base for shares, then the finder on 1h/4h with walk-forward
  and the cost check; live signals from IG prices only if something survives.
- Kept #212 (add-on): the big finder search (3 triggers, 4 filters), paused; resume asked (Q6).
- Kept #154: stock filters on 95 stocks (PEAD #145, PFRD #155 with full history from Alpha Vantage premium).
- Kept #66 results (Market Mood Board options data) as daily share filters, once they survive event studies.
- Kept #211: course ideas (Friday-earnings filter, vol / Sharpe weighting, purified alpha, signal transforms).
- Kept #204 / #205: Deflated Sharpe + PBO beside every backtest (the finder already reports a deflated Sharpe bar);
  time-series momentum baseline (AIR).

## 98 shares with full history (2026-12-01, night)

- Shares now come from Market Mood Board's Alpha Vantage adjusted daily bars (US from 1999, London from 2005), with
  IG candles as the fallback. `StockData.sources` (kept in `D\stocks.json`) remembers each stock's source; when it
  changes, the stock's file is rebuilt whole instead of joining two sources (different sessions, adjusted vs not).
  The spread charged comes from Market Mood Board (IG quotes, else a scaled high-low estimate). Test:
  test_stocks.py::test_alpha_vantage_bars_replace_ig_candles_whole_and_bring_their_spread.
- The board now loads 137 instruments: 28 FX pairs, 11 indices / metals / oil and 98 shares (D and W).
- The big finder search (Kept #212) was restarted on all 137 instruments (3 triggers, 4 filters, 4h / D, 27.8m
  combinations, walk-forward + cost check). Log: `%LOCALAPPDATA%\MarketStrategyBoard\finder_watch_20261201b.log`.

## Still to do (updated 2026-12-01)

- Kept #212: read the big search by walk-forward only (luck bar rises with 27.8m trials).
- Kept #214: hourly shares (hourly base for shares, finder on 1h / 4h); asked (Q8).
- Kept #154: stock filters on 98 shares with full history (PEAD #145, PFRD #155).
- Kept #66 results as daily share filters once they survive event studies.
- Kept #211 course ideas; #204 / #205 DSR + PBO, TSMOM baseline.

## UI review 2 and speed (Kept #231-#244, #255-#258, #260; 2026-12-01/02 night)

Every card and pop-up checked again in headless Edge at 1424px (screenshots, an overflow / clipping audit script and
a contrast check), then the slow loads profiled (the browser's network timings, cProfile of a refresh, per-group
timings of the scan).
- Layout: #232 forming patterns are their own labelled group above the signals ("x.x ATR to confirm"); #233 sort
  arrows after the label; #234 built-in strategies look read-only; #235 About grows with its text; #236 Run backtest
  stays beside its menus; #237 the condition editor is 720px wide (all seven operators on one row) and "n ?" is level
  with "candles ago"; #240 export choices one per line; #241 examples separated; #242 one dialog heading style and
  Close button; #243 picker names on one line; #244 small text in headings not in capitals; #231 dark text on the
  light accent / buy / sell colours in the dark theme (5.6-6.9:1, was 2.8:1); #260 the finder's Max combinations box
  fits 50,000,000.
- Speed (before -> after, measured):
  - #255 news: kinds that change daily or slower are kept for hours (`news.KIND_SECONDS`: earnings 2 h, decisions
    1 h, research 3 h, revisions / trends / COT / rates 6 h, short interest 12 h; the rest 10 minutes as before); one
    kept-open HTTP connection per thread (http.client; a connection the server closed is replaced once; errors are
    still raised as urllib's); the market-wide percentiles use a rolling rank (the same numbers in the last 5 years;
    1985's first year differs, where the smoothing leaves blanks) and are worked out once per answer; unchanged share
    files aren't rewritten. A full refresh: 100-134 s -> 68 s.
  - #256 `board.scan_all(..., keep=)` and `forming_now(..., keep=)`: a group on another base than the board's (the
    shares, D / W) keeps its scan and forming list with a fingerprint of its candles (every row and column: blake2b
    of `pd.util.hash_pandas_object`) and of the strategies, reused while both are unchanged (~9 s a refresh).
  - #257 the strength is worked out at the end of each refresh: /api/strength 3.2 s -> 16 ms on the first visit.
  - #258 shares keep the same history_days window as the currencies (`stocks.within_days`): 393,899 -> 113,670 share
    rows; a signal's track record from a cold start: never finished in 10+ minutes -> 75 s.
- Measured but not slow enough to change: the news step's own work (decision moves, US surprises, as-of lookups) is
  ~10 s a refresh; it depends on the newest prices, so it can't simply be kept.
- Tests: tests/test_refresh_speed.py (9: kept scans and forming lists, a strategy change, the window, kind TTLs, the
  percentile, one connection and a closed one replaced, nothing listening, unchanged files). 1184 passing.
- Open from the review: #261 divide-by-zero warnings from patterns.py:732 flood logs\server.log; #262 the main
  process's memory (4.9-11.8 GB; free RAM fell to 1.2 GB during a refresh while the finder ran).

## Code review fixes and the user guide (Kept #261, #276, #168; 2026-12-02)

- #261 `patterns.quality`: an apex only for lines that start apart and converge (it divided by zero for lines that
  started together; 73 warnings a run in logs\server.log). Test: test_no_apex_for_lines_that_start_together.
- #276 `__main__.QuietConnectionResets`: drops Windows' harmless asyncio connection-reset tracebacks from the log
  (72 of them hid the real errors). Test: test_server_logging.py.
- Found in the log and fixed in the add-on: #275 a backtest whose exits fell on a weekend crashed (see its DESIGN).
- #168 the user guide: a page for every card and pop-up under `wiki/docs/cards`, and a real Getting started.

## Still to do (updated 2026-12-02)

- Kept #262: memory: the main process holds 4.9-11.8 GB (news columns on 5 years of 15-minute candles); free RAM fell
  to 1.2 GB during a refresh with the finder running. Try float32 news columns, or news on the board window only.
- Kept #212: the big search (27.8m): 8.5m done at 01:23 2 Dec, ~820 a second, about 6.5 hours left. Judge it by
  walk-forward and the deflated Sharpe bar only.
- Q4: Edward's OK to commit the code (everything since 1 Dec is uncommitted; tests 1186 passing).
- The 1 Dec list stands: #214 hourly shares, #154 stock filters, #66 options as filters, #211, #204 / #205.

## Bug hunt fixes and notes (Kept #279, #283, #284; 2 Dec 2026)

- #279 the finder form now loads a running search's custom trigger / filter / exit lists into the selection.
- Open: #283 charge share spreads relative to each trade's price (today a fixed amount from the latest close, over the
  whole history); #284 timestamps in logs\server.log.

## Times in the server log (Kept #284, 2 Dec 2026; live at the next restart)

`logs\server.log` had no times, so an old error couldn't be told from a new one. `cmd_serve` now calls
`setup_logging()` (root logger, warnings and up as before, `%(asctime)s %(levelname)s %(name)s: %(message)s`,
Python's warnings routed through logging with `captureWarnings`) and gives uvicorn `uvicorn_log_config()` (its own
formatters with the time in front). Not live until the board restarts, which waits for the big search (#212, #286).
Test: test_server_logging.py; 1187 passing.
Live from the 2 Dec 2026 22:05 restart (Edward chose to restart now, Q11), with the finder's restart fix (#286).
`service stop` kills only the launcher's processes: the finder's idle worker processes outlived it and were stopped
by hand (to do: stop the server's child processes too).

## Still to do (updated 2026-12-02, late)

- Kept #212: the big search's walk-forward starts again from window 1 (22:05 restart, Q11). It runs 23:00-08:00 each
  night: 6 windows x ~9.4 h, done around 9 Dec, then the cost check; delete the two Windows tasks after. Judge it by
  walk-forward and the deflated Sharpe bar only.
- To tick Kept #286: the 08:00 3 Dec save holds `ctx["wf"]`. To tick Kept #284: the first warning in logs\server.log
  after the restart has a time (no warnings yet when checked).
- `service stop`: stop the server's child processes too (the finder workers outlived it on 2 Dec).
- Kept #262: memory (4.9-11.8 GB in the main process): float32 news columns, or news on the board window only.
- Kept #283: charge share spreads relative to each trade's price.
- Kept #214: the hourly base for shares, after Market Mood Board's backfills finish (~19:00-20:00 3 Dec).
- The 1 Dec list stands: #154 stock filters, #66 options as filters, #211, #204 / #205.
- Done: ~~Q4 commit the code~~ ✓ (committed and pushed 2 Dec), ~~#261~~ ✓, ~~#276~~ ✓, ~~#279~~ ✓, ~~Q11~~ ✓.

## Still to do (updated 2026-12-10)

- **Q12 (Questions card): outside-data filters that block.** Attention, MacroRisk, YieldCurve, YieldDiff,
  LeadingDiff, RateDecision, SinceDecision, DataSurprise, SinceData, Earnings, SinceEarnings, Revisions,
  ShortChange, ShortDays and RelStrength say "Ignored when there's no data" but block: `NEWS_INDICATORS` in
  `engine/strategy.py` was last extended on 25 Nov (Crowd). Fix needs Edward's OK (a registry flag is safer than
  the list), then rerun finds and track records that used them. `news.py`'s docstring ("a filter on it blocks") is
  out of date too. The customer guide says which filters block meanwhile.
- Tests: truncation (no look-ahead) tests for Cycle, Smooth / SmoothSlope, SR, BOS and OrderBlock. A one-off check
  on 10 Dec gave identical earlier values for all of them.
- The monotone level-fill rule (decided 2026-11-23) is still not built; the Boards Wiki says so.
- Customer wiki (10 Dec): the API page is written; `api-reference.md` comes from the Boards Wiki's
  `tools/api_reference.py` (rerun after API changes) and `reference/indicators.md` from `wiki/tools/indicator_reference.py`.
- The 2 Dec list above is unchanged tonight.

## The chart API's `history=true` (11 Dec 2026, for MarketRobotBoard's breakout robot)

`GET /api/chart/{pair}?history=true` draws from everything kept (`history_candles`: `history_days` = 1,826, as the
backtest add-on sees it) instead of the live board's `board_days` (365). Additive: without it nothing changes.
MarketRobotBoard v0.5 pages back through the whole history of patterns with it (`end`, 3,000 candles a page).
Test: tests/test_chart.py `test_api_chart_history_draws_from_everything_kept`. Live since the restart at ~19:05.

## Found 11 Dec 2026: the pattern history misses some patterns a live search would have seen (fix needs Edward's OK)

Checked on real candles while building MarketRobotBoard v0.5 (its DESIGN.md has the details):
- Cut at 30 random points (EURUSD, USDJPY, XAUUSD on 1h and 4h): nothing in the full history depends on the future.
  But some patterns found on a cut history are missing from the full one.
- Replayed candle by candle (every 2nd 4h candle; EURUSD, USDJPY, XAUUSD, GBPJPY, SPX500): of 1,593 patterns a live
  search would have seen, **132 (8%; 5-13% by instrument) aren't in the full history**; none the other way round.
  Mostly trend patterns (triangles, wedges, channels).
- They did worse: target first 40% (49 of 123) against 48% for the kept ones (662 of 1,380), about 2 standard errors.
- **1h replay (every 4th candle):** EURUSD 72 of 1,152 missing (6.2%), target first 35.2% against 52.1%; XAUUSD 82 of
  1,130 (7.3%), 43.9% against 50.7%. Together 154 of 2,282 (6.7%), about 40% against 51%: about 3 standard errors.
  Mostly triangles and wedges, then the other trend patterns and harmonics.
- **Why:** `pivots()` keeps the more extreme of two same-kind swings in a row. Live, the earlier swing was the last one
  until the later one replaced it, and a pattern built on it could confirm in between; the full history never has
  that window. Live signals (a fresh search each candle) see these patterns; backtests, the finder, track records and
  MarketRobotBoard's breakout history don't. So pattern backtests are slightly optimistic.
- `test_new_patterns_never_look_ahead` passes because it checks one random series at one cut point.
- **Proposed fix:** `pivots()` also returns the replaced swings, with when they were replaced; each pattern search adds
  the windows ending at a replaced swing, confirming only before the replacement was confirmed. A replay test (many
  cut points on a long random series: everything found live is in the full history) would then pass. It changes every
  pattern backtest and finder result, so it waits for Edward's OK.

## Still to do (updated 2026-12-11)

- **Edward:** OK the pattern-history fix above (replaced swings), then rerun pattern finds and track records.
- The 10 Dec list stands (Q12: outside-data filters block on missing data; luck bar checks on the next search).
