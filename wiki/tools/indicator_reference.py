"""Write the customer wiki's reference of every indicator, pattern and filter, straight from the code.

Every entry comes from the registry (`engine/registry.py`: description, settings, outputs) and the setting tooltips
(`engine/param_help.py`), so the page can't drift from what the board does. Re-run it whenever an indicator is
added or changed:

    .venv\\Scripts\\python.exe wiki\\tools\\indicator_reference.py

Writes wiki/docs/reference/indicators.md. A new indicator not yet in GROUPS lands under "Other" and is printed.
"""

from __future__ import annotations

import re
from pathlib import Path

from marketstrategyboard.engine.param_help import help_for
from marketstrategyboard.engine.registry import INDICATORS, Ref

OUT = Path(__file__).resolve().parents[1] / "docs" / "reference" / "indicators.md"

# (title, plain-words intro, names) in the order they appear on the page
GROUPS = [
    ("Moving averages, bands and trend lines",
     "Lines drawn on the price itself. Compare them with the close, e.g. `close crosses_above EMA(50)`.",
     ["SMA", "EMA", "WMA", "VWAP", "Bollinger", "Keltner", "Donchian", "Smooth", "SmoothSlope", "PSAR", "Supertrend",
      "Ichimoku", "Fan"]),
    ("Momentum oscillators",
     "How hard price is pushing. They move around a middle value (50 for RSI, 0 for MACD), so the usual rules are "
     "crossing a level or crossing the middle.",
     ["RSI", "Stochastic", "StochRSI", "MACD", "CCI", "WilliamsR", "ROC", "MFI", "CMF", "OBVSlope", "Aroon", "ADX"]),
    ("Volatility and costs",
     "How big the candles are, and how expensive it is to trade right now. They have no direction, so they are "
     "the same for buys and sells.",
     ["ATR", "VolRatio", "SpreadATR", "Rollover"]),
    ("Pivots, support and resistance",
     "Price levels where traders expect a reaction: yesterday's or last week's pivots, and zones built from old "
     "swing highs and lows.",
     ["Pivots", "PivotsW", "PivotsM", "Camarilla", "FibPivots", "SR", "SRZone", "SRPlay", "PivotPlay", "PivotPlayW"]),
    ("Divergences",
     "Price and an oscillator disagree between two swings. Each fires once, when the second swing is confirmed.",
     ["RSIDiv", "MACDDiv", "MACDHistDiv", "StochDiv", "CCIDiv"]),
    ("Candlestick patterns",
     "Shapes made by one to three candles. Each gives 1 on the candle that completes it (`.bull` or `.bear`). "
     "The two families let one rule cover several patterns.",
     ["Engulfing", "PinBar", "Star", "Soldiers", "Marubozu", "InsideBreak", "ReversalCandles", "MomentumCandles"]),
    ("Chart patterns",
     "Bigger shapes built from swing highs and lows. Each fires when the pattern is confirmed (usually a close "
     "through its key line). The three families let one rule cover many patterns.",
     ["DoubleExtreme", "TripleExtreme", "HeadShoulders", "AscendingTriangle", "DescendingTriangle",
      "SymmetricalTriangle", "RisingWedge", "FallingWedge", "RisingChannel", "FallingChannel", "Rectangle",
      "BroadeningFormation", "Gartley", "Bat", "Butterfly", "Crab", "DeepCrab", "Cypher",
      "TrianglesWedges", "Harmonics", "OtherPatterns"]),
    ("Price structure (ICT ideas)",
     "Gaps, stop runs and changes of trend structure, as described by the 'Inner Circle Trader' style of analysis.",
     ["FVG", "LiquiditySweep", "BOS", "OrderBlock"]),
    ("Cycles, look-alikes and seasons",
     "Repeating patterns in time: cycles in the price, past stretches that looked like now, and the time of day, "
     "week or year.",
     ["Cycle", "Match", "Seasonal", "SeasonalVol", "Calendar"]),
    ("News and attention (from Market Mood Board)",
     "Read from Market Mood Board. If it isn't running, or the date is before its history starts, a filter that "
     "uses these is skipped (the signal says 'ignored: no news') rather than blocking every signal.",
     ["NewsMood", "NewsVolume", "NewsClusters", "RiskMood", "Event", "Attention"]),
    ("Positioning: who is long and short",
     "What other traders hold: large speculators (COT), retail clients at brokers, and short interest in shares.",
     ["COT", "Retail", "Crowd", "ShortChange", "ShortDays"]),
    ("Rates, yields and the economy",
     "Interest rates, bond yields, central bank decisions and economic data, each only from when it was published.",
     ["RateDiff", "YieldDiff", "YieldCurve", "RateDecision", "SinceDecision", "DataSurprise", "SinceData",
      "LeadingDiff", "MacroRisk", "Commodity"]),
    ("Shares only",
     "For shares: company results, analysts' forecasts, and how a share is doing against its market.",
     ["Earnings", "SinceEarnings", "Revisions", "RelStrength"]),
]

KIND = {
    "price": "a line on the price: compare it with `close` (or another line)",
    "oscillator": "an oscillator: compare it with a number",
    "paired": "a buy/sell pair: `.bull` is the buy side, `.bear` (or the matching output) the sell side",
    "neutral": "no direction: the same rule is used for buys and sells",
}


def ref_text(name: str, output: str | None = None) -> str:
    text = str(Ref.parse(f"{name}.{output}" if output else name))
    return text.replace("()", "")          # no settings: 'NewsMood', as people type it


def customer_text(text: str) -> str:
    """Descriptions sometimes carry Edward's to-do numbers ('Shares only (Kept #154): ...'): not for customers."""
    text = re.sub(r"\s*\(Kept #\d+(?:[,/ ]+#?\d+)*\)", "", text)
    text = re.sub(r"\s*Kept #\d+(?:[,/ ]+#?\d+)*:?", "", text)
    return text.strip().rstrip(".") + "."


def entry(ind) -> str:
    lines = [f"### {ind.name}", "", customer_text(ind.description), ""]
    if len(ind.outputs) > 1:
        outs = ", ".join(f"`{ref_text(ind.name, o)}`" for o in ind.outputs)
        lines.append(f"**Written as** {outs} · **Type:** {KIND.get(ind.kind, ind.kind)}")
    else:
        lines.append(f"**Written as** `{ref_text(ind.name)}` · **Type:** {KIND.get(ind.kind, ind.kind)}")
    extras = []
    if ind.centre is not None:
        extras.append(f"middle {ind.centre:g}")
    if ind.bounds is not None:
        extras.append(f"range {ind.bounds[0]:g} to {ind.bounds[1]:g}")
    if extras:
        lines[-1] += " · " + ", ".join(extras)
    lines.append("")
    if ind.params:
        helps = help_for(ind.name, dict(ind.params))
        lines += ["| Setting | Default | What it does |", "|---|---|---|"]
        for p, default in ind.params.items():
            lines.append(f"| `{p}` | {default:g} | {helps.get(p, '').replace('|', '/')} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    by_name = {i.name: i for i in INDICATORS.values()}
    placed = {n for _, _, names in GROUPS for n in names}
    other = sorted(set(by_name) - placed)
    if other:
        print("Not in any group yet (listed under Other):", ", ".join(other))
    missing = sorted(placed - set(by_name))
    if missing:
        print("In GROUPS but not registered (skipped):", ", ".join(missing))

    toc = []
    body = []
    groups = GROUPS + ([("Other", "Not sorted into a group yet.", other)] if other else [])
    for title, intro, names in groups:
        names = [n for n in names if n in by_name]
        if not names:
            continue
        toc.append(f"- **{title}:** " + ", ".join(f"[{n}](#{n.lower()})" for n in names))
        body += [f"## {title}", "", intro, ""] + [entry(by_name[n]) for n in names]

    page = [
        "# Every indicator, pattern and filter",
        "",
        "<!-- Generated by wiki/tools/indicator_reference.py from the board's code. Don't edit by hand: re-run it. -->",
        "",
        '!!! plain "In plain words"',
        f"    **What this is:** all {len(by_name)} building blocks you can use in a trigger, a filter, an exit or on "
        "the chart, what each one measures, and what its settings do.",
        "",
        "    **How to read an entry:** *Written as* is how it looks in a condition, with its default settings in "
        "brackets. Change a number to change a setting, e.g. `RSI(21)` instead of `RSI(14)`. Where there are several "
        "outputs, pick one after the dot, e.g. `Bollinger(20,2).lower`.",
        "",
        "    **Buys and sells:** you write rules for buys; the board makes the sell version itself. Lines on the "
        "price swap upper and lower, oscillators swap high and low levels, and pairs swap `.bull` and `.bear`. Things "
        "with no direction (like ATR) stay as they are.",
        "",
        "Sizes are measured in **ATR** (the typical candle size) wherever possible, so one setting works on every "
        "instrument and timeframe. See the [glossary](glossary.md) for any word you don't know.",
        "",
        "## Find it fast",
        "",
        *toc,
        "",
        *body,
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(page).rstrip() + "\n", encoding="utf-8")
    print(f"Wrote {OUT} ({len(by_name)} entries)")


if __name__ == "__main__":
    main()
