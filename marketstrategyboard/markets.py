"""The fixed universe MarketStrategyBoard works with: 8 currencies, 28 pairs, and the timeframes."""

from itertools import combinations

# Ordered by market convention priority: in a pair, the earlier currency is the base.
# e.g. EUR before USD gives EURUSD; GBP before JPY gives GBPJPY.
CURRENCIES: tuple[str, ...] = ("EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY")

# All 28 pairs, each written the way brokers quote it (base + quote).
PAIRS: tuple[str, ...] = tuple(base + quote for base, quote in combinations(CURRENCIES, 2))

# Timeframes in minutes. The smallest one in use comes from settings (base_timeframe);
# every larger one is built from it.
TIMEFRAMES: dict[str, int] = {
    "5m": 5,
    "10m": 10,
    "15m": 15,
    "1h": 60,
    "4h": 240,
    "D": 1440,
    "W": 10080,
}

# Timeframes shown on the dashboard by default (see DESIGN.md).
DEFAULT_TIMEFRAMES: tuple[str, ...] = ("15m", "1h", "4h", "D", "W")


def split_pair(pair: str) -> tuple[str, str]:
    """'EURUSD' -> ('EUR', 'USD')."""
    if pair not in PAIRS:
        raise ValueError(f"Unknown pair {pair!r}. MarketStrategyBoard only uses: {', '.join(PAIRS)}")
    return pair[:3], pair[3:]


def timeframes_from(base: str) -> tuple[str, ...]:
    """The dashboard timeframes at or above the base timeframe, e.g. '15m' -> 15m, 1h, 4h, D, W."""
    if base not in TIMEFRAMES:
        raise ValueError(f"Unknown timeframe {base!r}. Choose from: {', '.join(TIMEFRAMES)}")
    smaller_defaults = tuple(tf for tf in DEFAULT_TIMEFRAMES if TIMEFRAMES[tf] > TIMEFRAMES[base])
    return (base, *smaller_defaults)
