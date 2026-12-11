# MarketStrategyBoard API

Port **8765** (`http://127.0.0.1:8765`). Candles, signals, strategies, charts; the backtest add-on's routes are under `/api/plugins/backtest`.

42 endpoints, generated on 2026-12-11 from the running board's OpenAPI description. The board also serves an interactive version at `http://127.0.0.1:8765/docs`.

## Contents

- [candles](#candles) (1)
- [chart](#chart) (1)
- [conditions](#conditions) (1)
- [correlations](#correlations) (1)
- [feeds](#feeds) (1)
- [forming](#forming) (2)
- [indicators](#indicators) (1)
- [log](#log) (1)
- [plugins/backtest/backtest](#pluginsbacktestbacktest) (1)
- [plugins/backtest/finder](#pluginsbacktestfinder) (8)
- [plugins/backtest/null-test](#pluginsbacktestnull-test) (3)
- [plugins/backtest/signal-results](#pluginsbacktestsignal-results) (1)
- [plugins/backtest/signals](#pluginsbacktestsignals) (2)
- [plugins/backtest/status](#pluginsbackteststatus) (1)
- [plugins/backtest/stop-mode-list](#pluginsbackteststop-mode-list) (1)
- [plugins/backtest/stop-modes](#pluginsbackteststop-modes) (1)
- [plugins/backtest/track-record](#pluginsbacktesttrack-record) (1)
- [plugins/backtest/trades](#pluginsbacktesttrades) (1)
- [plugins/backtest/tune](#pluginsbacktesttune) (2)
- [refresh](#refresh) (1)
- [signals](#signals) (1)
- [spreads](#spreads) (1)
- [status](#status) (1)
- [strategies](#strategies) (5)
- [strategy-stats](#strategy-stats) (1)
- [strength](#strength) (1)

## candles

### `GET /api/candles/{pair}`

Candles

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `pair` | path | string | required |  |  |
| `tf` | query | string | "1h" |  |  |
| `bars` | query | integer | 200 | >= 1, <= 5000 |  |

## chart

### `GET /api/chart/{pair}`

Candles + the series a signal's conditions use + signal markers. See marketstrategyboard/chart.py.

history: draw from everything kept (history_days, as the backtest add-on sees it) instead of the live board's
board_days. Added 11 Dec 2026 for MarketRobotBoard's breakout robot, which pages back through the whole
history of patterns with `end`; the default is unchanged.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `pair` | path | string | required |  |  |
| `tf` | query | string | "1h" |  |  |
| `bars` | query | integer | 300 | >= 10, <= 3000 |  |
| `end` | query | string (optional) |  |  |  |
| `conditions` | query | list of string | [] |  |  |
| `side` | query | `BUY` / `SELL` (optional) |  |  |  |
| `strategy` | query | string | "core" |  |  |
| `method` | query | `rsi` / `stoch` | "rsi" |  |  |
| `refs` | query | list of string | [] |  |  |
| `zones` | query | list of string | [] |  |  |
| `focus` | query | string (optional) |  |  |  |
| `news_neutral_max` | query | number | 0.7 | >= 0, <= 1 |  |
| `pattern_order` | query | integer (optional) |  |  |  |
| `history` | query | boolean | false |  |  |

## conditions

### `GET /api/conditions/check`

Does the engine understand this condition? For the builder's condition dialog.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `text` | query | string | required |  |  |

## correlations

### `GET /api/correlations`

Pair correlations and lead-lag on candle returns (marketstrategyboard/correlations.py).

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `tf` | query | string | "1h" |  |  |
| `bars` | query | integer | 2000 | >= 100, <= 20000 |  |
| `lag` | query | integer | 3 | >= 1, <= 10 |  |
| `top` | query | integer | 15 | >= 1, <= 100 |  |

## feeds

### `GET /api/feeds`

What the outside-data filters receive right now: coverage and latest values per field and pair.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `days` | query | number | 7 |  |  |

## forming

### `GET /api/forming`

Patterns logged while forming (shape known, not yet confirmed), newest first.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `limit` | query | integer | 100 | >= 1, <= 2000 |  |
| `pair` | query | string (optional) |  |  |  |

### `GET /api/forming/now`

Patterns forming right now (shape known, near their line, not confirmed), with when each was
first seen if it's in the log.

## indicators

### `GET /api/indicators`

Every indicator the engine knows (the registry), for pickers in the dashboard.

## log

### `GET /api/log`

The signal log, newest first. Facts only: accuracy belongs to the paid add-on.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `limit` | query | integer | 100 | >= 1, <= 5000 |  |
| `pair` | query | string (optional) |  |  |  |
| `source` | query | `live` / `backfill` (optional) |  |  |  |

## plugins/backtest/backtest

### `GET /api/plugins/backtest/backtest`

A full backtest of a strategy's signals over the whole history (paid).
scope: "found" = only the pairs and timeframes it was found on (its own); "everywhere" = all of them.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy` | query | string | "core" |  |  |
| `pair` | query | string (optional) |  |  |  |
| `timeframe` | query | string (optional) |  |  |  |
| `stop_mode` | query | string (optional) |  |  |  |
| `scope` | query | string | "found" |  |  |

## plugins/backtest/finder

### `GET /api/plugins/backtest/finder/presets`

Finder Presets

### `GET /api/plugins/backtest/finder/runs`

Finished finder runs kept on disk, newest first (2026-12-09): kept 10 days, the newest 5 always.

### `POST /api/plugins/backtest/finder/runs/{run_id}/load`

Show a saved run's result again (not while a search is running).

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `run_id` | path | string | required |  |  |

### `GET /api/plugins/backtest/finder/sets`

What's in each built-in trigger / filter / exit set: the selection editor starts from a copy (#94).

### `POST /api/plugins/backtest/finder/start`

Start the strategy finder in the background (paid). Poll /finder/status.

Body: a JSON object (fields as described above).

### `GET /api/plugins/backtest/finder/status`

Finder Status

### `POST /api/plugins/backtest/finder/tune`

Tune one find from the last results: {"name": ...} (Edward, 2026-11-25: tuning moved to the results).

Body: a JSON object (fields as described above).

### `POST /api/plugins/backtest/finder/{action}`

Pause, resume or stop the running finder (stop ranks what it has tried so far). Resume takes
{"workers": N} to carry on with N workers.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `action` | path | string | required |  |  |

Body: a JSON object (fields as described above).

## plugins/backtest/null-test

### `POST /api/plugins/backtest/null-test/start`

The finder's settings plus "runs" (default 10) and "method" ("flip" or "shuffle").

Body: a JSON object (fields as described above).

### `GET /api/plugins/backtest/null-test/status`

Null Test Status

### `POST /api/plugins/backtest/null-test/stop`

Null Test Stop

## plugins/backtest/signal-results

### `GET /api/plugins/backtest/signal-results`

How each logged signal went (paid): joins the free signal history.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `limit` | query | integer | 2000 |  |  |

## plugins/backtest/signals

### `GET /api/plugins/backtest/signals/export`

The signal log as a JSON or CSV download (paid). days: only the last N days; limit: only the newest N
(Edward, 2026-11-25: choose how many / how far back in the export dialog).

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `format` | query | string | "json" |  |  |
| `strategy` | query | string (optional) |  |  |  |
| `pair` | query | string (optional) |  |  |  |
| `source` | query | string (optional) |  |  |  |
| `days` | query | number (optional) |  |  |  |
| `limit` | query | integer (optional) |  |  |  |

### `POST /api/plugins/backtest/signals/import`

{"signals": [...]} (the JSON export) or {"csv": "..."}: added as source = imported (paid).

Body: a JSON object (fields as described above).

## plugins/backtest/status

### `GET /api/plugins/backtest/status`

Status

## plugins/backtest/stop-mode-list

### `GET /api/plugins/backtest/stop-mode-list`

Stop Mode List

## plugins/backtest/stop-modes

### `GET /api/plugins/backtest/stop-modes`

Every stop mode on the same signals, in the spread chaos at rollover (paid).

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy` | query | string | "core" |  |  |
| `pair` | query | string (optional) |  |  |  |
| `timeframes` | query | string | "15m,1h" |  |  |
| `disaster` | query | number (optional) |  |  |  |

## plugins/backtest/track-record

### `GET /api/plugins/backtest/track-record`

Track Record

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy` | query | string | "core" |  |  |
| `pair` | query | string (optional) |  |  |  |
| `timeframe` | query | string (optional) |  |  |  |
| `signal` | query | string (optional) |  |  |  |

## plugins/backtest/trades

### `GET /api/plugins/backtest/trades`

Every backtested trade of a strategy (MarketRobotBoard's training data, Kept #72). The last table is
served at once after a refresh (stale: true) while the new one is worked out; fresh=true waits for it.
format=parquet: the table as Parquet (a tenth of the JSON's size, read in a blink); the details
(name, exits, rows, stale...) come in the X-Trades-Info header as JSON.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy` | query | string | "core" |  |  |
| `pair` | query | string (optional) |  |  |  |
| `timeframe` | query | string (optional) |  |  |  |
| `scope` | query | string | "found" |  |  |
| `fresh` | query | boolean | false |  |  |
| `format` | query | string | "json" |  |  |

## plugins/backtest/tune

### `POST /api/plugins/backtest/tune`

Tune a saved strategy from its backtest (Kept #86): {"strategy": id}. Offers a "(tuned)" copy.

Body: a JSON object (fields as described above).

### `GET /api/plugins/backtest/tune/status`

Tune Saved Status

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy` | query | string (optional) |  |  |  |

## refresh

### `POST /api/refresh`

Refresh

## signals

### `GET /api/signals`

Signals

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `method` | query | `rsi` / `stoch` | "rsi" |  |  |
| `bars` | query | integer | 1 | >= 1, <= 50 |  |
| `agree` | query | boolean | false |  |  |

## spreads

### `GET /api/spreads`

Typical spread in pips per pair and New York hour (needs bid/ask candles).

## status

### `GET /api/status`

Status

## strategies

### `GET /api/strategies`

Strategies

### `POST /api/strategies`

Save (or import) a strategy: {"strategy": {...}, "overwrite": false, "keep_both": false}.

Body: a JSON object (fields as described above).

### `GET /api/strategies/new-name`

Strategy New Name

### `DELETE /api/strategies/{strategy_id}`

Delete Strategy

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy_id` | path | string | required |  |  |

### `GET /api/strategies/{strategy_id}`

The strategy's file (what export saves). download=true sends it as a .json attachment.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy_id` | path | string | required |  |  |
| `download` | query | boolean | false |  |  |

## strategy-stats

### `GET /api/strategy-stats`

The free teaser: how many signals a strategy has logged. Accuracy needs the Backtest add-on.

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `strategy` | query | string | "core" |  |  |
| `pair` | query | string (optional) |  |  |  |
| `timeframe` | query | string (optional) |  |  |  |
| `signal` | query | string (optional) |  |  |  |

## strength

### `GET /api/strength`

Strength

| Parameter | In | Type | Default | Limits | About |
|---|---|---|---|---|---|
| `method` | query | `rsi` / `stoch` | "rsi" |  |  |
