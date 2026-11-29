# MarketStrategyBoard

A forex signal dashboard that shows **why** every signal fired, including currency strength, indicators, chart patterns and news, so a trade is understood before it's placed.

> Status: **v0.1 working**: live OANDA data, currency strength heatmap and ranked signals in a browser dashboard. See [`DESIGN.md`](DESIGN.md) for the full plan.

## Run it

```powershell
.venv\Scripts\python -m marketstrategyboard serve
```

This opens the dashboard at http://127.0.0.1:8000. It refreshes after every 15m candle close while it's running. Press Ctrl+C to stop.

## Setup (Windows, first time)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[api,dev]"
copy settings.example.toml settings.toml   # then add your OANDA token
python -m marketstrategyboard update                   # download a year of candles (~45s)
cd web; npm install; npm run build; cd ..  # build the dashboard (needs Node.js)
pytest
```

`settings.toml` holds your API token and is git-ignored. Never commit it.

**Working on the dashboard:** run `python -m marketstrategyboard serve --no-browser`, and in `web/` run `npm run dev`, then open http://localhost:5173. It reloads as you edit.

## Commands

| Command | What it does |
|---|---|
| `python -m marketstrategyboard serve` | dashboard and API |
| `python -m marketstrategyboard update` | download missing candles |
| `python -m marketstrategyboard strength [--method stoch]` | strength heatmap in the terminal |
| `python -m marketstrategyboard signals [--agree] [--bars N]` | ranked signals in the terminal |
| `python -m marketstrategyboard show EURUSD` | latest stored candles |
| `python -m marketstrategyboard info` | settings (token hidden) and cache status |

## Layout

```
marketstrategyboard/
  markets.py   the 8 currencies, 28 pairs and timeframes
  config.py    loads settings.toml (token is never printed)
  board.py     glue: cache -> engine -> results
  data/        data adapters (CSV, OANDA) + Parquet cache
  engine/      numpy/pandas: resampling, indicators, strength, signals
  api/         FastAPI: serves results and the built dashboard
  static/      the built dashboard (generated, git-ignored)
web/           React + TypeScript dashboard source (Vite)
tests/
DESIGN.md      the plan and decisions
idea.txt       original brainstorm notes
```

## Disclaimer

MarketStrategyBoard is an analysis tool, not financial advice. Trading foreign exchange carries a high risk of losing money.
