"""The universe MarketStrategyBoard works with: 8 currencies, 28 pairs, the timeframes, and (since 2026-11-30, step 1
of moving to stocks) other OANDA instruments: stock indices, metals and oil.

The code still says "pair" for any instrument's symbol (EURUSD, SPX500, XAUUSD): renaming it everywhere would touch
hundreds of lines for nothing. What differs between kinds lives here:
  * pip size (FX pips; points for indices; 0.1 for gold...), and how many units a "lot" is (100,000 for FX, 1 for CFDs)
  * the currency prices are in (FX: the quote; others: their own), for position sizing
  * the currencies it's exposed to: FX = base (+1) and quote (-1); others = their home currency (+1), which is what
    rate decisions and the economic calendar use for them. Pair-only features (currency strength, COT, carry, OANDA's
    books, commodity links, per-currency news mood) are simply empty for non-FX instruments.
"""

from dataclasses import dataclass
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


@dataclass(frozen=True)
class Instrument:
    symbol: str          # what the board calls it (file names, API, strategies)
    kind: str            # fx | index | metal | energy
    oanda: str           # OANDA's instrument name
    currency: str        # what its price is in (sizing)
    home: str            # the currency whose news and central bank move it most (FX: the base)
    pip: float           # one "pip" (FX) or "point" (others)
    name: str
    spread: float = 0.0  # typical spread as a price difference (non-FX: OANDA's median, 2026-11-30); 0 = use FX rules
    scale: float = 1.0   # money (in `currency`) per 1.0 of price: 0.01 for shares priced in pence or cents
    base: str | None = None   # its own base timeframe ("D" for shares: daily candles only); None = the board's

    @property
    def is_fx(self) -> bool:
        return self.kind == "fx"

    @property
    def unit(self) -> str:
        return "pips" if self.is_fx else "points"

    @property
    def lot(self) -> float:
        """Units in one lot: 100,000 for FX; 1 for a CFD (one index point or ounce per unit) or one share."""
        return 100_000.0 if self.is_fx else 1.0


def _fx(pair: str) -> Instrument:
    b, q = pair[:3], pair[3:]
    return Instrument(pair, "fx", f"{b}_{q}", q, b, 0.01 if q == "JPY" else 0.0001, f"{b}/{q}")


# Step 1 of stocks (Edward, 2026-11-30): OANDA instruments with 5 years of 15m bid/ask history on this account
# (checked 2026-11-30; DE40 is still DE30 at OANDA). JP225_USD is priced in dollars but moved by Japan.
OTHERS: tuple[Instrument, ...] = (
    Instrument("SPX500", "index", "SPX500_USD", "USD", "USD", 1.0, "S&P 500", 0.4),
    Instrument("NAS100", "index", "NAS100_USD", "USD", "USD", 1.0, "Nasdaq 100", 1.7),
    Instrument("US30", "index", "US30_USD", "USD", "USD", 1.0, "Dow Jones 30", 2.0),
    Instrument("UK100", "index", "UK100_GBP", "GBP", "GBP", 1.0, "FTSE 100", 1.6),
    Instrument("DE30", "index", "DE30_EUR", "EUR", "EUR", 1.0, "DAX 40", 1.7),
    Instrument("JP225", "index", "JP225_USD", "USD", "JPY", 1.0, "Nikkei 225", 8.0),
    Instrument("AU200", "index", "AU200_AUD", "AUD", "AUD", 1.0, "ASX 200", 3.2),
    Instrument("XAUUSD", "metal", "XAU_USD", "USD", "USD", 0.1, "Gold", 0.27),
    Instrument("XAGUSD", "metal", "XAG_USD", "USD", "USD", 0.01, "Silver", 0.015),
    Instrument("BCOUSD", "energy", "BCO_USD", "USD", "USD", 0.01, "Brent crude", 0.03),
    Instrument("WTIUSD", "energy", "WTICO_USD", "USD", "USD", 0.01, "WTI crude", 0.03),
)
EXTRAS: tuple[str, ...] = tuple(i.symbol for i in OTHERS)
INSTRUMENTS: dict[str, Instrument] = {**{p: _fx(p) for p in PAIRS}, **{i.symbol: i for i in OTHERS}}


# Shares (Kept #153): registered at run time from Market Mood Board's followed stocks (see stocks.py). Daily only;
# prices in pence (London) or cents (US), so a point is 1p / 1c.
STOCKS: dict[str, Instrument] = {}


def register_stock(ticker: str, name: str, currency: str, spread: float = 0.0) -> Instrument:
    i = Instrument(ticker.upper(), "stock", "", currency, currency, 1.0, name, spread, scale=0.01, base="D")
    INSTRUMENTS[i.symbol] = STOCKS[i.symbol] = i
    return i


def base_of(symbol: str, default: str) -> str:
    """An instrument's base timeframe: its own ("D" for shares) or the board's."""
    i = INSTRUMENTS.get(symbol)
    return i.base if i is not None and i.base else default


def instrument(symbol: str) -> Instrument:
    try:
        return INSTRUMENTS[symbol.upper()]
    except KeyError:
        raise ValueError(f"Unknown instrument {symbol!r}. MarketStrategyBoard uses the 28 pairs and "
                         f"{', '.join(EXTRAS)}") from None


def is_instrument(symbol: str) -> bool:
    return str(symbol).upper() in INSTRUMENTS


def is_fx(symbol: str) -> bool:
    return symbol in PAIRS


def instruments(settings=None) -> tuple[str, ...]:
    """Everything the board loads: the 28 pairs plus the extras chosen in settings ([data] instruments = [...]).
    By default every extra with OANDA, none with CSV files (the sample data is FX only)."""
    chosen = getattr(settings, "instruments", None)
    if chosen is None:
        chosen = EXTRAS if getattr(settings, "provider", "csv") == "oanda" else ()
    return PAIRS + tuple(s for s in EXTRAS if s in set(chosen))


def pip_size(symbol: str) -> float:
    """0.01 for JPY-quoted pairs, 0.0001 for other pairs; a point for indices, and so on (see OTHERS)."""
    i = INSTRUMENTS.get(symbol)
    if i is not None:
        return i.pip
    return 0.01 if symbol.endswith("JPY") else 0.0001       # an unknown 6-letter pair (tests, CSV files)


def exposures(symbol: str) -> list[tuple[str, float]]:
    """The currencies an instrument moves with: a pair = [(base, +1), (quote, -1)]; others = [(home, +1)]."""
    if is_fx(symbol):
        return [(symbol[:3], 1.0), (symbol[3:], -1.0)]
    i = INSTRUMENTS.get(symbol)
    return [(i.home, 1.0)] if i else []


def split_pair(pair: str) -> tuple[str, str]:
    """'EURUSD' -> ('EUR', 'USD'). Currency pairs only: callers that may get an index check is_fx first."""
    if pair not in PAIRS:
        raise ValueError(f"Unknown pair {pair!r}. MarketStrategyBoard only uses: {', '.join(PAIRS)}")
    return pair[:3], pair[3:]


def timeframes_from(base: str) -> tuple[str, ...]:
    """The dashboard timeframes at or above the base timeframe, e.g. '15m' -> 15m, 1h, 4h, D, W."""
    if base not in TIMEFRAMES:
        raise ValueError(f"Unknown timeframe {base!r}. Choose from: {', '.join(TIMEFRAMES)}")
    smaller_defaults = tuple(tf for tf in DEFAULT_TIMEFRAMES if TIMEFRAMES[tf] > TIMEFRAMES[base])
    return (base, *smaller_defaults)
