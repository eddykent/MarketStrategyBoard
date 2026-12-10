"""The indicator registry: one table describing every indicator, and references to their outputs.

Indicators only compute (see indicators.py). The registry adds what the rest of the
engine needs to use them generically: inputs, default parameters, named outputs, and
how each one mirrors between buys and sells.

A **reference** names one series: an indicator output, or a raw price field.

    "close"                     raw field
    "RSI(14)"                   single-output indicator
    "RSI"                       ...with default parameters
    "MACD(12,26,9).hist"        one output of a multi-output indicator
    "Bollinger(20,2).lower"
    "EMA(200)[1]"               the value one candle earlier

Adding an indicator = write the maths in indicators.py, then add one `Indicator(...)` below.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Literal, Mapping

import pandas as pd

from marketstrategyboard.engine import indicators as ind
from marketstrategyboard.engine import levels as lv
from marketstrategyboard.engine import analogs as an
from marketstrategyboard.engine import patterns as pat
from marketstrategyboard.engine import divergence as dv
from marketstrategyboard.engine import candles as cd
from marketstrategyboard.engine import levelplay as lp
from marketstrategyboard.engine import seasonal as ss

Prices = pd.Series | pd.DataFrame

# How a condition on this indicator turns into its mirror image for the opposite direction:
#   oscillator: flip the op, reflect numeric levels around `centre` (RSI below 30 -> above 70)
#   price:      flip the op, swap outputs via `mirror_outputs` (close below lower band -> above upper band)
#   paired:     keep the op, swap outputs (Aroon up above 70 -> Aroon down above 70)
#   neutral:    no direction at all (ATR, ADX): the mirror is the same condition
Kind = Literal["oscillator", "price", "paired", "neutral"]

FIELDS = ("open", "high", "low", "close")
FIELD_MIRROR = {"open": "open", "high": "low", "low": "high", "close": "close"}


@dataclass(frozen=True)
class Indicator:
    name: str
    func: Callable
    inputs: tuple[str, ...]              # which price fields the function takes, in order
    params: dict[str, float]             # parameter names and defaults, in positional order
    outputs: tuple[str, ...]             # names of the returned series, in order
    kind: Kind
    description: str
    centre: float | None = None          # oscillators: the level that means "neutral"
    bounds: tuple[float, float] | None = None
    mirror_outputs: dict[str, str] = field(default_factory=dict)
    # Patterns: drawn as shapes on the candles rather than as a line. Called with the candles and
    # parameters; returns a list of drawable patterns (see engine/patterns.py, Pattern.to_dict).
    draw: Callable | None = None
    # Drawn over the candles on charts too (same call and format as `draw`), but NOT a chart pattern: it keeps
    # its normal condition builder and isn't slow for the finder (divergences: a line between the two swings).
    overlay: Callable | None = None

    def __post_init__(self):
        if self.kind == "oscillator" and self.centre is None:
            raise ValueError(f"{self.name}: an oscillator needs a centre")
        if self.kind == "paired" and not self.mirror_outputs:
            raise ValueError(f"{self.name}: a paired indicator needs mirror_outputs")

    @staticmethod
    def _input(candles: Mapping[str, Prices], f: str) -> Prices:
        """A price field; bid/ask fields are NaN when the source has none (e.g. CSV files)."""
        if f in candles:
            return candles[f]
        if f.startswith(("bid_", "ask_", "news_", "book_", "ext_")):
            return candles["close"] * float("nan")
        raise KeyError(f)

    def compute(self, candles: Mapping[str, Prices], params: tuple) -> dict[str, Prices]:
        result = self.func(*(self._input(candles, f) for f in self.inputs), *params)
        result = result if isinstance(result, tuple) else (result,)
        return dict(zip(self.outputs, result, strict=True))


INDICATORS: dict[str, Indicator] = {i.name.upper(): i for i in [
    Indicator("SMA", ind.sma, ("close",), {"n": 20}, ("value",), "price",
              "Simple moving average of the close"),
    Indicator("EMA", ind.ema, ("close",), {"n": 20}, ("value",), "price",
              "Exponential moving average of the close"),
    # Candlestick patterns (Kept #91): 1 on the candle that completes the pattern; keep = hold it N candles (filters)
    Indicator("Engulfing", cd.engulfing, ("open", "high", "low", "close"),
              {"min_body": 0.3, "trend": 5, "keep": 1, "n": 14}, ("bull", "bear"), "paired",
              "Engulfing candle: after a fall, an up candle whose body covers the previous down candle's body (bull); "
              "the mirror after a rise (bear). e.g. 'Engulfing.bull above 0'", bounds=(0, 1),
              mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("PinBar", cd.pin_bar, ("open", "high", "low", "close"),
              {"wick": 2.0, "min_range": 0.5, "trend": 5, "keep": 1, "n": 14}, ("bull", "bear"), "paired",
              "Pin bar: a hammer after a fall (long lower wick, body at the top: bull) or a shooting star after a rise "
              "(long upper wick: bear). e.g. 'PinBar.bull above 0'", bounds=(0, 1),
              mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("Star", cd.star, ("open", "high", "low", "close"),
              {"min_body": 0.5, "small": 0.3, "trend": 5, "keep": 1, "n": 14}, ("bull", "bear"), "paired",
              "Morning star (bull) / evening star (bear): a big candle, a small one, then a big one the other way "
              "closing past the first one's middle", bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("Soldiers", cd.soldiers, ("open", "high", "low", "close"), {"min_body": 0.4, "keep": 1, "n": 14},
              ("bull", "bear"), "paired",
              "Three white soldiers (bull) / three black crows (bear): three strong candles in a row the same way, "
              "each opening inside the last body", bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("Marubozu", cd.marubozu, ("open", "high", "low", "close"),
              {"min_body": 1.0, "max_wick": 0.1, "keep": 1, "n": 14}, ("bull", "bear"), "paired",
              "Marubozu: a big candle with (almost) no wicks, up (bull) or down (bear): momentum, often a breakout",
              bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("InsideBreak", cd.inside_break, ("open", "high", "low", "close"), {"within": 3, "keep": 1, "n": 14},
              ("bull", "bear"), "paired",
              "Inside bar breakout: a candle inside the previous one's range, then the first close above that "
              "'mother' candle's high (bull) or below its low (bear)", bounds=(0, 1),
              mirror_outputs={"bull": "bear", "bear": "bull"}),
    # the six candlestick patterns as two families (Edward, 2026-12-10), searched by the finder instead of one by one
    Indicator("ReversalCandles", cd.reversal_candles, ("open", "high", "low", "close"),
              {"trend": 5, "keep": 1, "n": 14}, ("bull", "bear"), "paired",
              "Any reversal candle: engulfing, pin bar (hammer / shooting star) or morning / evening star, after a "
              "move the other way (bull = up). The finder searches this family; the single patterns are for charts "
              "and tuning. e.g. 'ReversalCandles.bull above 0'", bounds=(0, 1),
              mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("MomentumCandles", cd.momentum_candles, ("open", "high", "low", "close"), {"keep": 1, "n": 14},
              ("bull", "bear"), "paired",
              "Any momentum candle: three white soldiers / black crows, marubozu or inside-bar breakout (bull = up). "
              "The finder searches this family; the single patterns are for charts and tuning. "
              "e.g. 'MomentumCandles.bull above 0'", bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull"}),
    # Volume (Kept #75): OANDA tick volume
    Indicator("MFI", ind.mfi, ("high", "low", "close", "volume"), {"n": 14}, ("value",), "oscillator",
              "Money Flow Index: a volume-weighted RSI, 0 to 100 (80 overbought, 20 oversold). FX volume = tick volume",
              centre=50, bounds=(0, 100)),
    Indicator("CMF", ind.cmf, ("high", "low", "close", "volume"), {"n": 20}, ("value",), "oscillator",
              "Chaikin Money Flow, -1 to 1: closes near the highs on volume (above 0, buying) or the lows (below 0)",
              centre=0, bounds=(-1, 1)),
    Indicator("OBVSlope", ind.obv_slope, ("close", "volume"), {"n": 20}, ("value",), "oscillator",
              "On-balance volume against its own EMA, in standard deviations: above 0 = volume coming in on up candles "
              "faster than usual", centre=0),
    Indicator("VWAP", ind.vwap, ("high", "low", "close", "volume"), {"n": 20}, ("value",), "price",
              "Rolling volume-weighted average price over n candles. e.g. 'close crosses_above VWAP'"),
    Indicator("VolRatio", ind.vol_ratio, ("volume",), {"n": 20}, ("value",), "neutral",
              "Volume / its average over the n candles before: 2 = twice the usual activity. No direction: a filter "
              "for breakouts on volume, e.g. 'VolRatio above 1.5'"),
    Indicator("WMA", ind.wma, ("close",), {"n": 20}, ("value",), "price",
              "Weighted moving average of the close: the newest closes count most (weights n ... 1)"),
    Indicator("Fan", ind.ma_fan, ("high", "low", "close"), {"kind": 1, "fast": 20, "mid": 50, "slow": 200, "n": 14},
              ("bull", "bear", "width_bull", "width_bear"), "paired",
              "Moving-average fan-out: bull = 1 while close > fast MA > mid MA > slow MA, bear the mirror (a trend "
              "in full flow). kind: 0 SMA, 1 EMA, 2 WMA. width = fast-to-slow gap in ATR while it holds. e.g. "
              "'Fan(1,20,50,200).bull crosses_above 0.5' (just formed) or '... above 0.5' as a filter",
              bounds=None, mirror_outputs={"bull": "bear", "bear": "bull", "width_bull": "width_bear",
                                           "width_bear": "width_bull"}),
    Indicator("Bollinger", ind.bollinger, ("close",), {"n": 20, "k": 2.0}, ("lower", "mid", "upper"), "price",
              "Bollinger Bands: n-candle average +/- k standard deviations",
              mirror_outputs={"lower": "upper", "mid": "mid", "upper": "lower"}),
    Indicator("RSI", ind.rsi, ("close",), {"n": 14}, ("value",), "oscillator",
              "Wilder's Relative Strength Index", centre=50, bounds=(0, 100)),
    Indicator("Stochastic", ind.stochastic, ("high", "low", "close"), {"n": 14, "smooth": 3}, ("value",),
              "oscillator", "Stochastic %K (smoothed)", centre=50, bounds=(0, 100)),
    Indicator("MACD", ind.macd, ("close",), {"fast": 12, "slow": 26, "signal": 9}, ("line", "signal", "hist"),
              "oscillator", "MACD: fast EMA minus slow EMA, its signal line, and the gap between them", centre=0),
    Indicator("Aroon", ind.aroon, ("high", "low"), {"n": 25}, ("up", "down"), "paired",
              "Aroon: how recently the n-candle high (up) and low (down) were made", bounds=(0, 100),
              mirror_outputs={"up": "down", "down": "up"}),
    Indicator("CCI", ind.cci, ("high", "low", "close"), {"n": 20}, ("value",), "oscillator",
              "Commodity Channel Index: distance of the typical price from its average, in mean deviations",
              centre=0),
    Indicator("DoubleExtreme", pat.double_extreme_events, ("high", "low", "close"),
              {"order": pat.ORDER, "tolerance": pat.TOLERANCE, "depth": pat.DEPTH}, ("bottom", "top"), "paired",
              "Double bottom / double top, confirmed by a close through the neckline: 1 on that candle, else 0",
              bounds=(0, 1), mirror_outputs={"bottom": "top", "top": "bottom"},
              draw=lambda c, order, tolerance, depth: [
                  p.to_dict() for p in pat.double_extremes(c["high"], c["low"], c["close"], order, tolerance, depth)]),
    Indicator("ATR", ind.atr, ("high", "low", "close"), {"n": 14}, ("value",), "neutral",
              "Wilder's Average True Range: typical candle size, including gaps"),
    Indicator("ADX", ind.adx, ("high", "low", "close"), {"n": 14}, ("adx", "plus_di", "minus_di"), "paired",
              "Wilder's ADX: trend strength 0-100 (adx), and which side leads (plus_di vs minus_di)",
              bounds=(0, 100), mirror_outputs={"adx": "adx", "plus_di": "minus_di", "minus_di": "plus_di"}),
    Indicator("WilliamsR", ind.williams_r, ("high", "low", "close"), {"n": 14}, ("value",), "oscillator",
              "Williams %R: where the close sits in the recent range, -100 (bottom) to 0 (top)",
              centre=-50, bounds=(-100, 0)),
    Indicator("StochRSI", ind.stoch_rsi, ("close",), {"n": 14, "smooth": 3}, ("k", "d"), "oscillator",
              "Stochastic RSI 0-100: the stochastic of RSI, quicker to turn than RSI", centre=50, bounds=(0, 100)),
    Indicator("ROC", ind.roc, ("close",), {"n": 12}, ("value",), "oscillator",
              "Rate of change: % move over the last n candles", centre=0),
    Indicator("Donchian", ind.donchian, ("high", "low"), {"n": 20}, ("lower", "mid", "upper"), "price",
              "Donchian channel: the n-candle high and low (use [1] for breakouts, e.g. Donchian.upper[1])",
              mirror_outputs={"lower": "upper", "mid": "mid", "upper": "lower"}),
    Indicator("Keltner", ind.keltner, ("high", "low", "close"), {"n": 20, "mult": 2.0, "atr_n": 10},
              ("lower", "mid", "upper"), "price", "Keltner channel: EMA(n) +/- mult x ATR",
              mirror_outputs={"lower": "upper", "mid": "mid", "upper": "lower"}),
    Indicator("SpreadATR", ind.spread_atr, ("high", "low", "close", "bid_open", "ask_open", "bid_close", "ask_close"),
              {"n": 14}, ("value",), "neutral",
              "The spread as a fraction of ATR: what trading costs, in candle sizes (needs bid/ask prices). "
              "e.g. 'SpreadATR below 0.15' keeps out of the spread chaos"),
    Indicator("NewsMood", ind.news_mood, ("news_mood",), {}, ("value",), "oscillator",
              "The pair's news mood from Market Mood Board: base currency minus quote, -2..+2, known at the "
              "candle's close (15 minute lag). With the news: 'NewsMood above 0.1' (buy on good news, sell on bad). "
              "Contrarian: 'NewsMood below -0.1' (buy on bad news, sell on good). Ignored when there's no news",
              centre=0, bounds=(-2, 2)),
    Indicator("COT", ind.cot, ("news_cot",), {}, ("value",), "oscillator",
              "Big speculators' positioning (CFTC Commitments of Traders, weekly, via Market Mood Board): the base "
              "currency's 3-year COT index minus the quote's, -100..+100. Counts from the Friday release, not the "
              "Tuesday data date. Contrarian (crowded trades unwind): 'COT below -50' buys when speculators are "
              "heavily short the pair. Trend: 'COT above 20'. Ignored when there's no COT data",
              centre=0, bounds=(-100, 100)),
    Indicator("Retail", ind.retail, ("book_retail", "book_orders"), {}, ("positions", "orders"), "oscillator",
              "OANDA's retail clients (order and position books): positions = % of traders long minus 50, orders = "
              "% of pending orders that are buys minus 50 (-50..+50, 0 = evenly split). Counts 20 minutes after each "
              "snapshot. Usually read contrarian: 'Retail.positions below -20' buys when over 70% of traders are "
              "short. Ignored when there's no book data (needs OANDA)",
              centre=0, bounds=(-50, 50)),
    Indicator("Crowd", ind.crowd, ("news_crowd_ig", "news_crowd_myfxbook"), {}, ("ig", "myfxbook", "both"),
              "oscillator",
              "Retail crowd positioning from Market Mood Board (not broker-specific like Retail): % of traders long "
              "minus 50, -50..+50, 0 = evenly split. ig = IG's clients, myfxbook = Myfxbook's community (demo "
              "accounts included), both = their average. Read every 30 minutes; a reading counts from when it was "
              "read and goes stale after 2 hours. Usually contrarian: 'Crowd.both below -20' buys when over 70% "
              "of traders are short (sells mirror). Ignored when there's no reading (needs IG / Myfxbook in "
              "Market Mood Board's Setup)",
              centre=0, bounds=(-50, 50)),
    Indicator("RateDiff", ind.rate_diff, ("news_rate_diff",), {}, ("value",), "oscillator",
              "Interest rate differential (the carry): base currency's central bank policy rate minus the quote's, "
              "% a year (BIS, via Market Mood Board). Holding a pair with a positive differential earns the gap "
              "(roughly, as swap). e.g. 'RateDiff above 1' only buys pairs that pay to hold (sells mirror). "
              "Ignored when there's no rate data",
              centre=0, bounds=(-20, 20)),
    Indicator("Commodity", ind.commodity_change, ("ext_commodity",), {"n": 24}, ("change",), "oscillator",
              "The pair's commodity link (OANDA prices): oil for CAD, copper and gold for AUD (none for NZD: no "
              "dairy price). change = % move of the base currency's commodities minus the quote's over n candles, "
              "e.g. USDCAD's is minus oil's move. 'Commodity.change above 1' buys when the base currency's "
              "commodities are rising. Ignored for pairs without a link",
              centre=0),
    Indicator("RelStrength", ind.rel_strength, ("close", "ext_index"), {"n": 20}, ("value",), "oscillator",
              "Shares only (Kept #154): the share's % move over n candles minus its home index's (S&P 500 for US "
              "shares, FTSE 100 for London), the index read at the share's close. Above 0 = beating the market. "
              "'RelStrength above 0' buys leaders, 'RelStrength(60) below -5' looks for laggards (sells mirror). "
              "Ignored for anything without an index (currency pairs, indices, metals)",
              centre=0, bounds=(-50, 50)),
    Indicator("NewsVolume", ind.news_volume, ("news_volume",), {}, ("ratio",), "neutral",
              "News flow about the pair (Market Mood Board): stories in the last 6 hours over the usual 6-hour count "
              "(1 = normal). A spike warns of volatility whichever way the news points: 'NewsVolume below 2' stays "
              "out of news storms, 'NewsVolume above 2' looks for them. Same for buys and sells. Ignored without news"),
    Indicator("RiskMood", ind.risk_mood, ("news_risk",), {}, ("value",), "oscillator",
              "Risk on / risk off (Market Mood Board): the mood of the risk currencies (AUD, NZD) and US indices "
              "minus the safe havens (JPY, CHF), about -2..+2, above 0 = risk on. The same for every pair; it "
              "matters for risk pairs: 'RiskMood above 0.1' buys AUDJPY in a risk-on market (sells mirror). "
              "Ignored when there's no news",
              centre=0, bounds=(-3, 3)),
    Indicator("Attention", ind.attention, ("news_attention", "news_wiki"), {}, ("trends", "wiki"), "neutral",
              "How much people are looking at the pair's currencies now versus usual (Market Mood Board), the busier "
              "of the two: trends = Google searches, wiki = Wikipedia page views (last 3 days over the 60 before). "
              "1 = normal, 2 = twice the usual. Not a direction: a warning of bigger moves and news. 'Attention."
              "trends below 1.5' stays out of the crowd, 'Attention.wiki above 1.5' looks for it. Same for buys and "
              "sells. Ignored when there's no data"),
    Indicator("MacroRisk", ind.macro_risk, ("news_vix", "news_credit", "news_stress", "news_gpr", "news_epu"), {},
              ("vix", "credit", "stress", "geopolitical", "uncertainty"), "neutral",
              "Where market-wide risk sits in its last year (Market Mood Board research data), as a percentile: 0 = "
              "the year's calmest, 100 = its most stressed. vix = VIX, credit = high-yield spread, stress = St. Louis "
              "financial stress, geopolitical = geopolitical risk index, uncertainty = US policy uncertainty (these two "
              "daily indices as a 7-day average: single days jump around). Each value counts from when it was published. 'MacroRisk.vix below 80' avoids stressed markets. The same "
              "for every pair, buys and sells. Ignored when there's no data"),
    Indicator("YieldCurve", ind.passthrough, ("news_curve",), {}, ("value",), "neutral",
              "The US yield curve: 10-year minus 2-year Treasury yield, % (FRED via Market Mood Board). Below 0 = "
              "inverted, often read as a recession warning. 'YieldCurve above 0' keeps to normal curves. The same "
              "for every pair, buys and sells. Ignored when there's no data"),
    Indicator("RateDecision", ind.rate_decision, ("news_cb_move", "news_cb_change"), {}, ("move", "change"),
              "oscillator",
              "The latest central bank decision by either of the pair's currencies (holds count), for post-decision "
              "drift (Market Mood Board's decision list since Dec 2021, checked against the candles). move = how far "
              "the pair went in the hour after it, in normal hours' standard deviations (+ = the pair rose); change "
              "= its rate change for the pair (+ = base bank hiked or quote bank cut, % points; 0 = hold). Counts "
              "from an hour after the decision, for 90 days. 'RateDecision.move above 2' with 'SinceDecision below 5' "
              "buys a strong reaction that may keep drifting (sells mirror). Ignored when there's no data",
              centre=0, bounds=(-20, 20)),
    Indicator("SinceDecision", ind.passthrough, ("news_cb_days",), {}, ("value",), "neutral",
              "Days since the latest central bank decision by either of the pair's currencies (from an hour after "
              "it; empty after 90 days). Pair it with RateDecision: 'SinceDecision below 5' keeps to the days "
              "after a decision. Same for buys and sells. Ignored when there's no data"),
    Indicator("Earnings", ind.earnings, ("news_eps_surprise", "news_eps_move"), {}, ("surprise", "move"),
              "oscillator",
              "Shares only (Kept #145): the latest earnings report, for post-earnings drift (PEAD). surprise = "
              "reported EPS over the analysts' estimate, % (+ = a beat; clipped to +-100); move = how far the share "
              "went on the report day, in its normal days' standard deviations (+ = it rose). Counts from the close "
              "of the report day, for 100 days. 'Earnings.surprise above 5' with 'SinceEarnings below 10' buys a "
              "beat that may keep drifting; 'Earnings.move above 2' trusts the market's verdict (sells mirror). "
              "Ignored for anything without earnings",
              centre=0, bounds=(-100, 100)),
    Indicator("SinceEarnings", ind.passthrough, ("news_eps_days",), {}, ("value",), "neutral",
              "Shares only: days since the latest earnings report (from the end of its report day; empty after 100 "
              "days). Pair it with Earnings: 'SinceEarnings below 10' keeps to the fortnight after a report, "
              "'SinceEarnings above 5' skips the first jumpy days. Same for buys and sells. Ignored without data"),
    Indicator("DataSurprise", ind.data_surprise, ("news_us_z", "news_us_move"), {}, ("z", "move"), "oscillator",
              "US data surprises (Kept #149) for anything with USD in it: the latest CPI, PPI, jobs report or JOLTS "
              "first print against its recent trend. z = the surprise in standard deviations, + = good for the dollar "
              "(higher inflation or jobs, lower unemployment), signed for the pair (USDJPY +, EURUSD -); move = how "
              "far the pair went in the hour after it, in normal hours. Counts from an hour after the release, for "
              "30 days. 'DataSurprise.z above 1' with 'SinceData below 0.5' buys a strong surprise in the hours "
              "after it (sells mirror). History since 2020 (ALFRED). Ignored without USD or data",
              centre=0, bounds=(-10, 10)),
    Indicator("SinceData", ind.passthrough, ("news_us_days",), {}, ("value",), "neutral",
              "Days since the latest US data release (CPI, PPI, jobs, JOLTS) for anything with USD in it, from an "
              "hour after it; empty after 30 days. 'SinceData below 0.25' keeps to the six hours after a release. "
              "Same for buys and sells. Ignored without data"),
    Indicator("ShortDays", ind.passthrough, ("news_si_days",), {}, ("value",), "neutral",
              "US shares only (Kept #101): days to cover from FINRA's short interest: shares sold short over average "
              "daily volume. High (say above 5) = a crowded short that could be squeezed if the price rises. Twice a "
              "month, each report counted ~2 weeks after its date. 'ShortDays above 3' with a buy trigger looks for "
              "squeezes. Same for buys and sells. Ignored without data"),
    Indicator("ShortChange", ind.passthrough, ("news_si_change",), {}, ("value",), "oscillator",
              "US shares only (Kept #101): % change in shares sold short since FINRA's previous report (+ = shorts "
              "adding). 'ShortChange below -10' buys while shorts cover (sells mirror: shorts piling in). Ignored "
              "without data",
              centre=0, bounds=(-100, 100)),
    Indicator("Revisions", ind.passthrough, ("news_eps_rev",), {}, ("value",), "oscillator",
              "Shares only (Kept #155): how much the analysts' consensus EPS for the next quarter to report moved "
              "over the last ~30 days, % (+ = raised; clipped to +-50), for post-forecast-revision drift: prices tend "
              "to follow upgrades slowly. 'Revisions above 2' buys shares being upgraded (sells mirror: below -2). "
              "Points come every few weeks (90/60/30/7 days before a report) and expire after 40 days. Ignored "
              "for anything without estimates",
              centre=0, bounds=(-50, 50)),
    Indicator("LeadingDiff", ind.passthrough, ("news_cli_diff",), {}, ("value",), "oscillator",
              "Currency pairs (Kept #59): the base currency's OECD composite leading indicator minus the quote's "
              "(100 = an economy on its long-term trend; monthly, counted 30 days after the month). Above 0 = the "
              "base economy looks stronger ahead. 'LeadingDiff above 1' buys pairs whose base economy leads (sells "
              "mirror). EUR uses Germany's; none for NZD or CHF. Values are first prints as published (the OECD "
              "revises them a lot), from mid-2018. Ignored without data",
              centre=0, bounds=(-10, 10)),
    Indicator("YieldDiff", ind.passthrough, ("news_yield_diff",), {}, ("value",), "oscillator",
              "Base currency's 10-year government yield minus the quote's, % (OECD monthly via Market Mood Board; "
              "EUR = German Bund), counted about six weeks after the month: a slow carry view next to RateDiff. "
              "'YieldDiff above 0.5' buys pairs whose base pays more (sells mirror). Ignored when there's no data",
              centre=0, bounds=(-10, 10)),
    Indicator("NewsClusters", ind.news_clusters, ("news_consensus", "news_stories"), {}, ("consensus", "stories"),
              "neutral",
              "How one-sided the pair's recent news is (Market Mood Board v0.5: same story across sources counted once, last few hours weigh most): "
              "consensus 0 = evenly split, 1 = every story points the same way (good base and bad quote news both "
              "count as up); stories = distinct stories in the last 24 hours. Pair it with NewsMood: 'NewsClusters."
              "consensus above 0.6' stands aside when the news conflicts, 'NewsClusters.stories above 2' needs more "
              "than one story. Same for buys and sells. Ignored when there's no news"),
    Indicator("Event", ind.event_minutes, ("news_event_to", "news_event_since"), {}, ("to", "since"), "neutral",
              "Minutes until (to) and since (since) the nearest high-impact scheduled release for either currency "
              "(central bank decisions, US CPI/payrolls/GDP/PCE), from Market Mood Board's official calendar. "
              "e.g. 'Event.to above 60' stays out in the hour before a release. Ignored when there's no calendar"),
    Indicator("Pivots", lv.pivots_daily, ("high", "low", "close"), {}, ("p", "r1", "r2", "r3", "s1", "s2", "s3"), "price",
              "Classic daily floor pivots from the previous trading day (17:00 New York): P and resistances R1-R3 / "
              "supports S1-S3. e.g. 'close crosses_above Pivots.r1'",
              mirror_outputs={"p": "p", "r1": "s1", "r2": "s2", "r3": "s3", "s1": "r1", "s2": "r2", "s3": "r3"}),
    Indicator("PivotsW", lv.pivots_weekly, ("high", "low", "close"), {}, ("p", "r1", "r2", "r3", "s1", "s2", "s3"), "price",
              "Classic floor pivots from the previous trading week. e.g. 'close above PivotsW.p'",
              mirror_outputs={"p": "p", "r1": "s1", "r2": "s2", "r3": "s3", "s1": "r1", "s2": "r2", "s3": "r3"}),
    Indicator("PivotsM", lv.pivots_monthly, ("high", "low", "close"), {}, ("p", "r1", "r2", "r3", "s1", "s2", "s3"), "price",
              "Classic floor pivots from the previous month. e.g. 'close crosses_above PivotsM.r1'",
              mirror_outputs={"p": "p", "r1": "s1", "r2": "s2", "r3": "s3", "s1": "r1", "s2": "r2", "s3": "r3"}),
    Indicator("Camarilla", lv.camarilla, ("high", "low", "close"), {},
              ("r1", "r2", "r3", "r4", "s1", "s2", "s3", "s4"), "price",
              "Camarilla levels from the previous day: C +/- range x 1.1 / (12, 6, 4, 2). Fades at R3/S3, breakouts "
              "through R4/S4. e.g. 'close crosses_below Camarilla.s3'",
              mirror_outputs={"r1": "s1", "r2": "s2", "r3": "s3", "r4": "s4", "s1": "r1", "s2": "r2", "s3": "r3", "s4": "r4"}),
    Indicator("FibPivots", lv.fib_pivots, ("high", "low", "close"), {}, ("p", "r1", "r2", "r3", "s1", "s2", "s3"), "price",
              "Fibonacci pivots from the previous day: P +/- 0.382, 0.618 and 1.0 x the range",
              mirror_outputs={"p": "p", "r1": "s1", "r2": "s2", "r3": "s3", "s1": "r1", "s2": "r2", "s3": "r3"}),
    Indicator("SR", lv.sr_levels, ("high", "low", "close"),
              {"order": 5, "lookback": 300, "tolerance": 0.25, "min_touches": 2}, ("support", "resistance"), "price",
              "Support and resistance zones: confirmed swing highs/lows of the last `lookback` candles merged within "
              "tolerance x ATR, at least `min_touches` swings. The nearest zone below the close (support) and above "
              "(resistance); a broken resistance becomes support. Compare with the previous candle's level for breaks: "
              "'close crosses_above SR.resistance[1]' (or use SRPlay)",
              mirror_outputs={"support": "resistance", "resistance": "support"}),
    Indicator("SRZone", lv.sr_zone, ("high", "low", "close"),
              {"order": 5, "lookback": 300, "tolerance": 0.25, "min_touches": 2},
              ("support_dist", "resistance_dist", "support_strength", "resistance_strength"), "paired",
              "Distance (in ATR) to the nearest support and resistance zones and their strength (swings in the zone). "
              "e.g. 'SRZone.resistance_dist above 1' (room to run before resistance), 'SRZone.support_strength above 2'",
              mirror_outputs={"support_dist": "resistance_dist", "resistance_dist": "support_dist",
                              "support_strength": "resistance_strength", "resistance_strength": "support_strength"}),
    Indicator("FVG", lv.fvg, ("high", "low", "close"), {"min_atr": 0.3, "n": 14},
              ("bull", "bear", "bull_size", "bear_size"), "paired",
              "ICT fair value gap: a three-candle gap at least min_atr x ATR wide, 1 on the candle that completes it; "
              "sizes in ATR. e.g. 'FVG.bull above 0'",
              bounds=None, mirror_outputs={"bull": "bear", "bear": "bull", "bull_size": "bear_size", "bear_size": "bull_size"}),
    Indicator("LiquiditySweep", lv.liquidity_sweep, ("high", "low", "close"), {"n": 20}, ("bull", "bear"), "paired",
              "ICT liquidity sweep (stop hunt): takes out the n-candle low but closes back above it (bull), or the "
              "high and closes back below (bear). 1 on that candle", bounds=(0, 1),
              mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("BOS", lv.break_of_structure, ("high", "low", "close"), {"order": 5}, ("bull", "bear"), "paired",
              "ICT break of structure: the close crosses the last CONFIRMED swing high (bull) or low (bear). "
              "1 on that candle", bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull"}),
    Indicator("OrderBlock", lv.order_block, ("open", "high", "low", "close"), {"mult": 1.5, "n": 14},
              ("bull", "bear", "low", "high"), "paired",
              "ICT order block: a displacement candle (body >= mult x ATR, closing past the last candle) right after "
              "an opposite candle. bull/bear = 1 on the displacement; low/high = that opposite candle's range "
              "(the block), carried forward. e.g. 'close below OrderBlock.high' for a retest",
              mirror_outputs={"bull": "bear", "bear": "bull", "low": "high", "high": "low"}),
    Indicator("RSIDiv", dv.rsi_divergence, ("high", "low", "close"), {"n": 14, "order": 5, "max_gap": 60, "keep": 1},
              ("bull", "bear", "hidden_bull", "hidden_bear"), "paired",
              "Divergence between price and RSI(n): bull = price lower low, oscillator higher low (reversal up); bear = "
              "price higher high, oscillator lower high; hidden_bull = price higher low, oscillator lower low "
              "(uptrend continuation); hidden_bear the opposite. Swings are confirmed pivots ('order' candles each "
              "side), so it fires 'order' candles after the second swing, never earlier; the two swings at most "
              "max_gap candles apart. 1 on that candle (keep > 1 holds it on that many candles: keep 10 = 'a "
              "divergence in the last 10 candles', for filters). e.g. 'RSIDiv.bull above 0' with 'RSI below 40'",
              bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull", "hidden_bull": "hidden_bear",
                                              "hidden_bear": "hidden_bull"},
              overlay=dv.overlay_for("rsi")),
    Indicator("MACDDiv", dv.macd_divergence, ("high", "low", "close"),
              {"fast": 12, "slow": 26, "signal": 9, "order": 5, "max_gap": 60, "keep": 1},
              ("bull", "bear", "hidden_bull", "hidden_bear"), "paired",
              "Divergence between price and the MACD line: bull = price lower low, oscillator higher low (reversal up); bear = "
              "price higher high, oscillator lower high; hidden_bull = price higher low, oscillator lower low "
              "(uptrend continuation); hidden_bear the opposite. Swings are confirmed pivots ('order' candles each "
              "side), so it fires 'order' candles after the second swing, never earlier; the two swings at most "
              "max_gap candles apart. 1 on that candle (keep > 1 holds it on that many candles: keep 10 = 'a "
              "divergence in the last 10 candles', for filters). e.g. 'MACDDiv.bull above 0' with 'RSI below 40'",
              bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull", "hidden_bull": "hidden_bear",
                                              "hidden_bear": "hidden_bull"},
              overlay=dv.overlay_for("macd")),
    Indicator("MACDHistDiv", dv.macd_hist_divergence, ("high", "low", "close"),
              {"fast": 12, "slow": 26, "signal": 9, "order": 5, "max_gap": 60, "keep": 1},
              ("bull", "bear", "hidden_bull", "hidden_bear"), "paired",
              "Divergence between price and the MACD histogram: bull = price lower low, oscillator higher low (reversal up); bear = "
              "price higher high, oscillator lower high; hidden_bull = price higher low, oscillator lower low "
              "(uptrend continuation); hidden_bear the opposite. Swings are confirmed pivots ('order' candles each "
              "side), so it fires 'order' candles after the second swing, never earlier; the two swings at most "
              "max_gap candles apart. 1 on that candle (keep > 1 holds it on that many candles: keep 10 = 'a "
              "divergence in the last 10 candles', for filters). e.g. 'MACDHistDiv.bull above 0' with 'RSI below 40'",
              bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull", "hidden_bull": "hidden_bear",
                                              "hidden_bear": "hidden_bull"},
              overlay=dv.overlay_for("macd_hist")),
    Indicator("StochDiv", dv.stoch_divergence, ("high", "low", "close"),
              {"n": 14, "smooth": 3, "order": 5, "max_gap": 60, "keep": 1},
              ("bull", "bear", "hidden_bull", "hidden_bear"), "paired",
              "Divergence between price and the Stochastic %K: bull = price lower low, oscillator higher low (reversal up); bear = "
              "price higher high, oscillator lower high; hidden_bull = price higher low, oscillator lower low "
              "(uptrend continuation); hidden_bear the opposite. Swings are confirmed pivots ('order' candles each "
              "side), so it fires 'order' candles after the second swing, never earlier; the two swings at most "
              "max_gap candles apart. 1 on that candle (keep > 1 holds it on that many candles, for filters). "
              "e.g. 'StochDiv.bull above 0' with 'Stochastic below 30'",
              bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull", "hidden_bull": "hidden_bear",
                                              "hidden_bear": "hidden_bull"}, overlay=dv.overlay_for("stoch")),
    Indicator("CCIDiv", dv.cci_divergence, ("high", "low", "close"), {"n": 20, "order": 5, "max_gap": 60, "keep": 1},
              ("bull", "bear", "hidden_bull", "hidden_bear"), "paired",
              "Divergence between price and CCI: bull = price lower low, oscillator higher low (reversal up); bear = "
              "price higher high, oscillator lower high; hidden_bull = price higher low, oscillator lower low "
              "(uptrend continuation); hidden_bear the opposite. Swings are confirmed pivots ('order' candles each "
              "side), so it fires 'order' candles after the second swing, never earlier; the two swings at most "
              "max_gap candles apart. 1 on that candle (keep > 1 holds it on that many candles, for filters). "
              "e.g. 'CCIDiv.bull above 0' with 'CCI below -100'",
              bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull", "hidden_bull": "hidden_bear",
                                              "hidden_bear": "hidden_bull"}, overlay=dv.overlay_for("cci")),
    Indicator("SRPlay", lp.sr_play, ("open", "high", "low", "close"),
              {"order": 5, "lookback": 300, "tolerance": 0.25, "min_touches": 2, "touch": lp.TOUCH, "margin": lp.MARGIN,
               "within": lp.WITHIN}, ("bounce_bull", "bounce_bear", "break_bull", "break_bear", "retest_bull", "retest_bear", "fakeout_bull", "fakeout_bear"), "paired",
              "Bounces and breakouts at support / resistance zones (the SR indicator's): bounce (touches support within touch x ATR and closes back above as an up candle), break "
              "(closes more than margin x ATR through the level), retest (after a break, the first return to the "
              "broken level within `within` candles that holds), fakeout (pierces more than margin x ATR but closes "
              "back). Levels are taken as they stood before the candle. 1 on that candle. e.g. 'SRPlay.retest_bull "
              "above 0'",
              bounds=(0, 1), mirror_outputs=lp.MIRROR),
    Indicator("PivotPlay", lp.pivot_play, ("open", "high", "low", "close"),
              {"touch": lp.TOUCH, "margin": lp.MARGIN, "within": lp.WITHIN}, ("bounce_bull", "bounce_bear", "break_bull", "break_bear", "retest_bull", "retest_bear", "fakeout_bull", "fakeout_bear"), "paired",
              "Bounces and breakouts at the daily floor pivots (nearest of P, R1-R3, S1-S3 each side): bounce (touches support within touch x ATR and closes back above as an up candle), break "
              "(closes more than margin x ATR through the level), retest (after a break, the first return to the "
              "broken level within `within` candles that holds), fakeout (pierces more than margin x ATR but closes "
              "back). Levels are taken as they stood before the candle. 1 on that candle. e.g. 'PivotPlay.retest_bull "
              "above 0'",
              bounds=(0, 1), mirror_outputs=lp.MIRROR),
    Indicator("PivotPlayW", lp.pivot_play_weekly, ("open", "high", "low", "close"),
              {"touch": lp.TOUCH, "margin": lp.MARGIN, "within": lp.WITHIN}, ("bounce_bull", "bounce_bear", "break_bull", "break_bear", "retest_bull", "retest_bear", "fakeout_bull", "fakeout_bear"), "paired",
              "Bounces and breakouts at the weekly floor pivots: bounce (touches support within touch x ATR and closes back above as an up candle), break "
              "(closes more than margin x ATR through the level), retest (after a break, the first return to the "
              "broken level within `within` candles that holds), fakeout (pierces more than margin x ATR but closes "
              "back). Levels are taken as they stood before the candle. 1 on that candle. e.g. 'PivotPlayW.retest_bull "
              "above 0'",
              bounds=(0, 1), mirror_outputs=lp.MIRROR),
    Indicator("Cycle", lv.cycle, ("close",), {"n": 64, "min_period": 6}, ("period", "sine", "lead"), "oscillator",
              "Dominant cycle from a rolling Fourier transform of the last n closes: period (candles) and the sine of "
              "its phase with a 45-degree lead. Turns often come near 'Cycle.sine crosses_above Cycle.lead'. "
              "(A filter on period shouldn't be mirrored.)", centre=0),
    Indicator("Match", an.match, ("close",), {"n": 10, "ahead": 5, "k": 20, "lookback": 500}, ("bias", "move", "error"),
              "oscillator",
              "AIR's MatchPattern: the k past stretches most like the last n moves (scaled by volatility), from the "
              "last `lookback` candles, using only stretches whose next `ahead` candles had already happened. "
              "bias = how many went up next (-1..+1), move = their average next move (in volatility units), "
              "error = how close they were. e.g. 'Match.bias above 0.4' and 'Match.error below 0.8'. "
              "(A filter on error shouldn't be mirrored.)", centre=0),
    Indicator("Smooth", an.smooth_value, ("close",), {"n": 64, "keep": 4}, ("value",), "price",
              "Fourier-denoised price: each trailing window of n closes keeps only its `keep` slowest waves (mirrored "
              "so the latest end isn't distorted). e.g. 'close crosses_above Smooth'"),
    Indicator("SmoothSlope", an.smooth_slope, ("close",), {"n": 64, "keep": 4}, ("slope", "curve"), "oscillator",
              "Direction and steepness of the denoised price: slope = its change per candle, curve = the change in "
              "slope, both in typical one-candle moves (usually ~0.04; above 0.1 is the steepest tenth). e.g. 'SmoothSlope.slope above 0.1' (rising steadily), "
              "'SmoothSlope.curve crosses_above 0' (turning up)", centre=0),
    # Kept #161: seasonality learned walk-forward from the pair's own trailing history (engine/seasonal.py)
    Indicator("Seasonal", lambda c, years: ss.seasonal(c, years)[0], ("close",), {"years": 2}, ("value",),
              "oscillator",
              "Direction by time slot (Kept #161): this hour of the week's (daily: day of the week's) average move, in "
              "t units, learned from the last `years` of the pair's own candles that had already closed; describes "
              "the NEXT candle. Above 2 = that slot has tended to rise. 'Seasonal above 2' buys a slot that usually "
              "rises (sells mirror). Checked 1 Dec: hour-of-day direction barely repeats, so let the null test judge",
              centre=0, bounds=(-10, 10)),
    Indicator("SeasonalVol", lambda c, years: ss.seasonal(c, years)[1], ("close",), {"years": 2}, ("value",),
              "neutral",
              "How busy the next candle's time slot usually is (Kept #161): its typical move over the average slot's, "
              "from the last `years` (1 = normal; London-New York overlap ~2, late New York ~0.4 on EURUSD). Very "
              "stable from year to year. 'SeasonalVol above 1' trades only busy hours, 'SeasonalVol below 0.6' "
              "skips dead ones. Same for buys and sells"),
    Indicator("Calendar", ss.calendar, ("close",), {"years": 2}, ("dom", "month"), "oscillator",
              "Calendar seasonality (Kept #161), from daily closes: dom = this day of the month's average daily move "
              "in t units over the last `years` (turn of the month, month-end flows); month = this calendar month's, "
              "over every earlier year. 'Calendar.dom above 2' buys days of the month that usually rise (sells "
              "mirror). Needs a couple of years of history",
              centre=0, bounds=(-10, 10)),
    Indicator("Rollover", ind.rollover, ("close",), {}, ("to", "since"), "neutral",
              "Minutes until (to) and since (since) the 17:00 New York rollover, when spreads blow out. "
              "e.g. 'Rollover.to above 60'"),
    Indicator("PSAR", ind.parabolic_sar, ("high", "low"), {"step": 0.02, "max_step": 0.2}, ("value",), "price",
              "Parabolic SAR: a trailing stop under price in uptrends, over it in downtrends"),
    Indicator("Supertrend", ind.supertrend, ("high", "low", "close"), {"n": 10, "mult": 3.0}, ("value",), "price",
              "Supertrend: an ATR trailing line that flips when the close crosses it"),
    Indicator("Ichimoku", ind.ichimoku, ("high", "low"), {"tenkan": 9, "kijun": 26, "senkou": 52},
              ("conversion", "base", "span_a", "span_b"), "price",
              "Ichimoku: conversion and base lines, and the cloud (span A/B), without the look-ahead lagging span"),
]}


def _pattern(name, events, draw, params, description) -> Indicator:
    """A chart pattern as a registry entry: outputs bull/bear are 1 on the confirming candle, else 0."""
    return Indicator(name, events, ("high", "low", "close"), params, ("bull", "bear"), "paired", description,
                     bounds=(0, 1), mirror_outputs={"bull": "bear", "bear": "bull"}, draw=draw)


_SHAPE = {"order": pat.ORDER, "tolerance": pat.TOLERANCE, "depth": pat.DEPTH}
_PATTERNS = [
    _pattern("TripleExtreme", pat.shape_events("TripleExtreme"), pat.shape_draw("TripleExtreme"), _SHAPE,
             "Triple bottom / top: three swings at the same level, confirmed by a close through the neckline"),
    _pattern("HeadShoulders", pat.shape_events("HeadShoulders"), pat.shape_draw("HeadShoulders"), _SHAPE,
             "Inverse head and shoulders / head and shoulders, confirmed by a close through the (sloped) neckline"),
]
for _key in pat.HARMONICS:
    _label = pat.HARMONIC_NAMES.get(_key, _key)
    _PATTERNS.append(_pattern(_key, pat.harmonic_events(_key), pat.harmonic_draw(_key), {"order": 3},
                              f"Harmonic {_label} (XABCD, AIR's ratios): fires when D is confirmed"))
for _cls in pat.TREND_CLASSES:
    _PATTERNS.append(_pattern(_cls.title().replace(" ", ""), pat.trend_events(_cls), pat.trend_draw(_cls),
                              {"order": pat.ORDER},
                              f"{_cls}: lines through the last swings; fires on a close outside them (bull = up)"))
for _fam, _desc in pat.PATTERN_FAMILIES.items():               # Kept #159: any member of the family
    _PATTERNS.append(_pattern(_fam, pat.family_events(_fam), pat.family_draw(_fam),
                              _SHAPE if _fam == "OtherPatterns" else {"order": 3 if _fam == "Harmonics" else pat.ORDER},
                              f"{_desc}. Fires when any of them is confirmed (bull = up). The finder searches these "
                              f"families; single patterns are for charts and tuning"))
INDICATORS.update({p.name.upper(): p for p in _PATTERNS})


def get_indicator(name: str) -> Indicator:
    try:
        return INDICATORS[name.upper()]
    except KeyError:
        raise ValueError(f"Unknown indicator {name!r}. Known: {', '.join(i.name for i in INDICATORS.values())}") \
            from None


# --- references ------------------------------------------------------------------------

_REF = re.compile(r"^\s*([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*(?:\.\s*(\w+))?\s*(?:\[\s*(\d+)\s*\])?\s*$")


@dataclass(frozen=True)
class Ref:
    """One series: a raw price field (`indicator=None`) or one output of an indicator."""
    name: str                        # field name, or indicator name as registered
    params: tuple = ()               # full parameter values, in the indicator's order
    output: str | None = None
    shift: int = 0                   # candles back: 1 = the previous candle's value

    @property
    def indicator(self) -> Indicator | None:
        return None if self.name in FIELDS else get_indicator(self.name)

    @property
    def kind(self) -> Kind:
        return "price" if self.indicator is None else self.indicator.kind

    @classmethod
    def parse(cls, text: str) -> Ref:
        m = _REF.match(text)
        if not m:
            raise ValueError(f"Can't read {text!r} as a reference, e.g. 'close', 'RSI(14)', 'MACD.hist'")
        name, args, output, shift = m.groups()
        shift = int(shift or 0)
        if name.lower() in FIELDS:
            if args is not None or output:
                raise ValueError(f"{name!r} is a price field: it takes no parameters or output")
            return cls(name.lower(), shift=shift)
        spec = get_indicator(name)
        params = dict(spec.params)
        names = list(spec.params)
        for i, a in enumerate(x.strip() for x in (args or "").split(",") if x.strip()):
            key, _, val = a.rpartition("=")
            key = key.strip() or (names[i] if i < len(names) else None)
            if key not in params:
                raise ValueError(f"{spec.name} has parameters {names}, got {a!r}")
            params[key] = _number(val)
        if output is None:
            if len(spec.outputs) > 1:
                raise ValueError(f"{spec.name} has several outputs; pick one: "
                                 + ", ".join(f"{spec.name}.{o}" for o in spec.outputs))
            output = spec.outputs[0]
        elif output not in spec.outputs:
            raise ValueError(f"{spec.name} has outputs {list(spec.outputs)}, got {output!r}")
        return cls(spec.name, tuple(params.values()), output, shift)

    def mirrored(self) -> Ref:
        """The same reference with outputs swapped for the opposite direction (lower <-> upper, high <-> low)."""
        spec = self.indicator
        if spec is None:
            return Ref(FIELD_MIRROR[self.name], shift=self.shift)
        return Ref(self.name, self.params, spec.mirror_outputs.get(self.output, self.output), self.shift)

    def __str__(self) -> str:
        spec = self.indicator
        if spec is None:
            text = self.name
        else:
            text = f"{spec.name}({','.join(_fmt(p) for p in self.params)})"
            if len(spec.outputs) > 1:
                text += f".{self.output}"
        return text + (f"[{self.shift}]" if self.shift else "")


def _number(text: str) -> float | int:
    x = float(text)
    return int(x) if x.is_integer() and "." not in text else x


def _fmt(x) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


# --- computing references ----------------------------------------------------------------

class Evaluator:
    """Computes references over one set of candles, each indicator only once.

    `candles` maps a price field to its prices: a single pair's candle DataFrame works,
    and so does {"close": panel, "high": panel, ...} with one column per pair.
    """

    def __init__(self, candles: Mapping[str, Prices]):
        self.candles = candles
        self._cache: dict[tuple, dict[str, Prices]] = {}

    def __call__(self, ref: Ref | str) -> Prices:
        ref = Ref.parse(ref) if isinstance(ref, str) else ref
        spec = ref.indicator
        if spec is None:
            series = self.candles[ref.name]
        else:
            key = (spec.name, ref.params)
            if key not in self._cache:
                self._cache[key] = spec.compute(self.candles, ref.params)
            series = self._cache[key][ref.output]
        return series.shift(ref.shift) if ref.shift else series
