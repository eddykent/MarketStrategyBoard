"""Loading MarketStrategyBoard settings.

Where settings come from, first match wins:
  1. the file named by the MARKETSTRATEGYBOARD_SETTINGS environment variable
  2. settings.toml in the current folder (handy while developing)
  3. settings.toml in the per-user config folder (what a buyer's install uses)
If none exist, built-in defaults are used (CSV provider, no token).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_config_dir, user_data_dir

from marketstrategyboard.markets import TIMEFRAMES

APP_NAME = "MarketStrategyBoard"
PROVIDERS = ("csv", "oanda")


@dataclass(frozen=True)
class Settings:
    provider: str = "csv"
    base_timeframe: str = "15m"
    history_days: int = 365               # candles to keep; older ones are fetched when this grows
    board_days: int = 365                 # how much of that the live board loads (the backtest add-on uses it all)
    cache_folder: Path = Path(user_data_dir(APP_NAME, appauthor=False))
    csv_folder: Path = Path("sample_data")
    oanda_environment: str = "practice"
    oanda_token: str = ""
    account_balance: float = 10_000.0     # [risk]: used to size positions, never sent anywhere
    account_currency: str = "GBP"
    risk_percent: float = 1.0             # % of the balance risked per trade
    news_enabled: bool = True             # [news]: read Market Mood Board's API when it's running
    news_url: str = "http://127.0.0.1:8766"
    news_lag_minutes: float = 15.0
    instruments: tuple[str, ...] | None = None   # [data] instruments: extras beyond the 28 pairs (None = default)
    source: Path | None = None  # which file these settings were loaded from

    def __post_init__(self) -> None:
        if self.provider not in PROVIDERS:
            raise ValueError(f"provider must be one of {PROVIDERS}, got {self.provider!r}")
        if self.base_timeframe not in TIMEFRAMES:
            raise ValueError(f"base_timeframe must be one of {tuple(TIMEFRAMES)}, got {self.base_timeframe!r}")
        if self.history_days <= 0 or self.board_days <= 0:
            raise ValueError("history_days and board_days must be positive")
        if self.oanda_environment not in ("practice", "live"):
            raise ValueError("oanda.environment must be 'practice' or 'live'")
        if self.account_balance <= 0 or not 0 < self.risk_percent <= 100:
            raise ValueError("[risk] account_balance must be positive and risk_percent between 0 and 100")
        if self.account_currency not in ("USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD"):
            raise ValueError("[risk] account_currency must be one of the 8 major currencies")
        if self.provider == "oanda" and not self.oanda_token:
            raise ValueError(
                "provider is 'oanda' but no token is set. Add it to settings.toml under [oanda] token = ..."
            )

    def __repr__(self) -> str:
        # Never print the token, e.g. in logs or error messages.
        token = "set" if self.oanda_token else "not set"
        return (
            f"Settings(provider={self.provider!r}, base_timeframe={self.base_timeframe!r}, "
            f"history_days={self.history_days}, cache_folder={str(self.cache_folder)!r}, "
            f"oanda_token={token}, source={str(self.source) if self.source else None!r})"
        )


def find_settings_file() -> Path | None:
    candidates = []
    if env := os.environ.get("MARKETSTRATEGYBOARD_SETTINGS"):
        candidates.append(Path(env))
    candidates.append(Path.cwd() / "settings.toml")
    candidates.append(Path(user_config_dir(APP_NAME, appauthor=False)) / "settings.toml")
    return next((p for p in candidates if p.is_file()), None)


def load_settings(path: Path | str | None = None) -> Settings:
    """Load settings from `path`, or from the first settings file found (see module docs)."""
    path = Path(path) if path else find_settings_file()
    if path is None:
        return Settings()

    with open(path, "rb") as f:
        raw = tomllib.load(f)

    data, csv, oanda = raw.get("data", {}), raw.get("csv", {}), raw.get("oanda", {})
    risk = raw.get("risk", {})
    news = raw.get("news", {})
    defaults = Settings()
    return Settings(
        provider=data.get("provider", defaults.provider),
        base_timeframe=data.get("base_timeframe", defaults.base_timeframe),
        history_days=int(data.get("history_days", defaults.history_days)),
        board_days=int(data.get("board_days", defaults.board_days)),
        cache_folder=Path(data["cache_folder"]) if data.get("cache_folder") else defaults.cache_folder,
        csv_folder=Path(csv.get("folder", defaults.csv_folder)),
        oanda_environment=oanda.get("environment", defaults.oanda_environment),
        oanda_token=oanda.get("token", ""),
        account_balance=float(risk.get("account_balance", defaults.account_balance)),
        account_currency=str(risk.get("account_currency", defaults.account_currency)).upper(),
        risk_percent=float(risk.get("risk_percent", defaults.risk_percent)),
        news_enabled=bool(news.get("enabled", defaults.news_enabled)),
        news_url=str(news.get("url", defaults.news_url)),
        news_lag_minutes=float(news.get("lag_minutes", defaults.news_lag_minutes)),
        instruments=tuple(str(x).upper() for x in data["instruments"]) if "instruments" in data else None,
        source=path,
    )
