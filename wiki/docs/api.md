# Connect your own tools (API)

!!! plain "In plain words"
    **What it is:** everything the dashboard shows comes from a small web service on your own computer. Your own
    scripts, spreadsheets or tools can ask it the same questions.

    **Where:** `http://127.0.0.1:8765` while the board is running. It only answers on this computer.

    **Try it:** open http://127.0.0.1:8765/docs in a browser for an interactive list where you can send requests and
    see the answers.

## The questions you'll use most

| Ask | You get |
|---|---|
| `GET /api/signals?bars=1` | the signals on the newest completed candle of each timeframe (`bars=4`: the newest four), with side, detail, stop, target and every filter |
| `GET /api/log?limit=100&pair=EURUSD` | the signal log, newest first; `source=live` or `backfill` to pick one kind |
| `GET /api/strength` | currency strength for the 8 currencies on every timeframe |
| `GET /api/candles/EURUSD?tf=1h&bars=200` | candles for one instrument and timeframe |
| `GET /api/strategies` | your strategies, as saved |
| `GET /api/indicators` | every indicator, pattern and filter with its settings (as in the [reference](reference/indicators.md)) |
| `GET /api/status` | when the data was last refreshed, and what's running |

With the Backtest add-on, its questions start with `/api/plugins/backtest/` (track records, backtests, tuning, the
finder).

## An example

```python
import json, urllib.request

with urllib.request.urlopen("http://127.0.0.1:8765/api/log?limit=1") as r:
    row = json.load(r)["rows"][0]
print(row["pair"], row["timeframe"], row["side"], row["signal"], row["first_seen"], row["bid"], row["ask"])
```

A signal log row looks like this (shortened):

```json
{"strategy": "core", "pair": "CADJPY", "timeframe": "15m", "time": "2026-12-10T02:30:00+00:00",
 "signal": "MACD bullish cross", "side": "BUY", "style": "momentum",
 "detail": "MACD(12,26,9) line crossed above its signal line",
 "components": [{"kind": "trigger", "condition": "MACD(12,26,9).hist crosses_above 0", "left": 0.000461, "right": 0.0},
                {"kind": "filter", "name": "currency strength", "timeframe": "1h", "value": -35.73, "passed": false}],
 "close": 112.627, "first_seen": "2026-12-10T02:46:24+00:00", "bid": 112.605, "ask": 112.618,
 "code_version": "481c739", "source": "live"}
```

- `time` is when the signal's candle **opened**; it was seen at `first_seen`, after the candle closed.
- `components` lists the trigger and every filter that was checked, with the values compared and whether it passed.
- `code_version` says which version of the board created the signal.

## Every endpoint

The full list, with every parameter and its limits, is in [the API reference](api-reference.md) (made from the
board's own description, so it matches the version you have).

!!! tip "Times are UTC"
    Every time in the API is in UTC (`+00:00`), whatever your computer's time zone.
