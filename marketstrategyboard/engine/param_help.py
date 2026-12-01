"""What each indicator setting means, in plain words: the tooltips in the condition dialog (Kept #88, Edward
2026-11-26: "add tooltips to things that haven't got a clarification, e.g. each pattern's settings").

GENERAL holds the usual meaning of a setting's name; BY_INDICATOR overrides it where an indicator uses the same name
differently (e.g. `keep` in Smooth vs in the divergences). Written from the code, not guessed: if an indicator's
maths changes, change its line here. `help_for` gives every setting of an indicator a line (a test checks that).
"""

from __future__ import annotations

GENERAL: dict[str, str] = {
    "n": "Length: how many candles it looks back over. Bigger = smoother and slower to react.",
    "order": "Swing size: a swing high/low must be the highest/lowest of this many candles on EACH side. It's only "
             "known this many candles later (no look-ahead), so bigger = fewer, bigger swings, confirmed later.",
    "fast": "Length of the fast moving average (candles).",
    "slow": "Length of the slow moving average (candles).",
    "signal": "Length of the signal line: an average of the main line (candles).",
    "smooth": "Extra smoothing: the %K line is averaged over this many candles to give %D.",
    "k": "Band width in standard deviations.",
    "mult": "Multiple of ATR (the average candle range).",
    "atr_n": "Length of the ATR used for the band width (candles).",
    "lookback": "How far back it looks for swings and levels (candles).",
    "years": "How many years of the pair's own past it learns from (trailing; only candles already closed).",
    "tolerance": "How close counts as 'the same level', in ATR: swings within this distance merge or match.",
    "min_touches": "How many swings a level needs before it counts (more = stronger, fewer levels).",
    "depth": "How deep the dip (or rise) between the peaks must be, in ATR: bigger = clearer, rarer patterns.",
    "margin": "How far past the level counts as through it, in ATR. Smaller = more breaks and fakeouts "
              "(0.5 chosen in the 2026-11-25 margin study).",
    "touch": "How close to the level counts as touching it, in ATR.",
    "within": "How many candles after a breakout a retest may come.",
    "keep": "Holds each event on for this many candles, so as a filter it means 'in the last N candles'. 1 = the "
            "event candle only.",
    "max_gap": "The two swings compared must be at most this many candles apart.",
    "step": "Acceleration step: how fast the SAR catches up with price as a trend goes on.",
    "max_step": "The most the acceleration can reach.",
    "min_atr": "Smallest gap that counts, in ATR.",
    "min_period": "Shortest cycle allowed (candles); shorter ones are treated as noise.",
    "tenkan": "Conversion line length (candles).",
    "kijun": "Base line length (candles).",
    "senkou": "Leading span B length (candles).",
    "ahead": "How many candles after each past match are averaged to say what came next.",
    # candlestick patterns (Kept #91)
    "min_body": "Smallest candle body that counts, in ATR: bigger = only strong candles.",
    "trend": "The move before a reversal pattern: the close must have fallen (bull) or risen (bear) over this many "
             "candles before it. 0 = no check.",
    "wick": "How long the wick must be, as a multiple of the body.",
    "min_range": "Smallest candle (high to low) that counts, in ATR.",
    "small": "Largest body the middle candle may have, in ATR.",
    "max_wick": "Largest each wick may be, as a share of the candle (0.1 = 10%).",
}

BY_INDICATOR: dict[tuple[str, str], str] = {
    ("InsideBreak", "within"): "How many candles after the inside bar the breakout close may come.",
    ("Fan", "kind"): "Which average: 0 = SMA (simple), 1 = EMA (exponential), 2 = WMA (weighted).",
    ("Fan", "fast"): "Length of the fast average (candles): price must be beyond it.",
    ("Fan", "mid"): "Length of the middle average (candles): between the fast and the slow.",
    ("Fan", "slow"): "Length of the slow average (candles): the trend's base.",
    ("Fan", "n"): "Length of the ATR the width is measured in (candles).",
    ("Smooth", "n"): "Window: each point is smoothed using the last n closes.",
    ("Smooth", "keep"): "How many of the slowest Fourier waves are kept: fewer = smoother (more noise removed).",
    ("SmoothSlope", "n"): "Window: each point is smoothed using the last n closes.",
    ("SmoothSlope", "keep"): "How many of the slowest Fourier waves are kept: fewer = smoother (more noise removed).",
    ("Cycle", "n"): "Window: the dominant cycle is found in the last n closes (Fourier transform).",
    ("Match", "n"): "How many recent moves make up the shape it looks for in the past.",
    ("Match", "k"): "How many of the closest past matches are averaged.",
    ("Match", "lookback"): "How far back it searches for matches (candles), using only the past.",
    ("Bollinger", "k"): "Band width: how many standard deviations above and below the average.",
    ("OrderBlock", "mult"): "How big the displacement candle's body must be, in ATR.",
    ("OrderBlock", "n"): "Length of the ATR (candles).",
    ("Supertrend", "mult"): "Distance of the line from price, in ATR: bigger = fewer flips.",
    ("Supertrend", "n"): "Length of the ATR (candles).",
    ("Keltner", "mult"): "Band distance from the average, in ATR.",
    ("FVG", "n"): "Length of the ATR (candles).",
    ("TripleExtreme", "tolerance"): "How close the three peaks (or troughs) must be, in ATR.",
    ("DoubleExtreme", "tolerance"): "How close the two peaks (or troughs) must be, in ATR.",
    ("HeadShoulders", "tolerance"): "How level the shoulders must be, in ATR.",
}

for _d in ("RSIDiv", "StochDiv", "CCIDiv"):            # the MACD ones take fast / slow / signal instead
    BY_INDICATOR.setdefault((_d, "n"), "Length of the oscillator it compares price with (candles).")


def help_for(name: str, params: dict) -> dict[str, str]:
    """A line for every setting of indicator `name`."""
    return {p: BY_INDICATOR.get((name, p)) or GENERAL.get(p, "") for p in params}
