"""Data layer: adapters that fetch candles from a provider, and the Parquet cache."""

from marketstrategyboard.config import Settings
from marketstrategyboard.data.base import COLUMNS, DataSource, empty_candles, normalise
from marketstrategyboard.data.cache import CandleCache, UpdateResult


def make_source(settings: Settings) -> DataSource:
    """Build the data source chosen in settings."""
    if settings.provider == "oanda":
        from marketstrategyboard.data.oanda import OandaSource
        return OandaSource(settings.oanda_token, settings.oanda_environment)
    if settings.provider == "csv":
        from marketstrategyboard.data.csv_source import CsvSource
        return CsvSource(settings.csv_folder)
    raise ValueError(f"Unknown provider {settings.provider!r}")


def make_cache(settings: Settings) -> CandleCache:
    return CandleCache(settings.cache_folder, settings.base_timeframe)


__all__ = ["COLUMNS", "CandleCache", "DataSource", "UpdateResult", "empty_candles",
           "make_cache", "make_source", "normalise"]
