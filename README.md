# FXBoard

A forex signal dashboard that shows **why** every signal fired, including currency strength, indicators, chart patterns and news, so a trade is understood before it's placed.

> Status: **v0.1 in progress**: project skeleton done; data layer next. See [`DESIGN.md`](DESIGN.md) for the full plan.

## Setup (Windows)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy settings.example.toml settings.toml   # then edit settings.toml
pytest
```

`settings.toml` holds your API token and is git-ignored. Never commit it.

## Layout

```
fxboard/
  markets.py   the 8 currencies, 28 pairs and timeframes
  config.py    loads settings.toml (token is never printed)
  data/        data adapters (CSV, OANDA) + Parquet cache        <- next
  engine/      numpy: strength, indicators, patterns, signals
  api/         FastAPI serving results to the dashboard
tests/
DESIGN.md      the plan and decisions
idea.txt       original brainstorm notes
```

## Disclaimer

FXBoard is an analysis tool, not financial advice. Trading foreign exchange carries a high risk of losing money.
