"""Trade plans: stop and target in pips, position size and money at risk, in the account's currency.

Sizing: risk a fixed share of the account on every trade (settings: [risk] account_balance,
account_currency, risk_percent). With the stop distance in pips and the value of one pip per
standard lot (100,000 units) in the account's currency:

    lots = money at risk / (stop pips x pip value per lot)

Pip values are converted from the pair's quote currency to the account currency using the latest
closes of the 28 pairs (e.g. a USDJPY pip is worth 1,000 JPY per lot; in GBP that's 1,000 / GBPJPY).
"""

from __future__ import annotations

import math

from marketstrategyboard.engine.signals import pip_size
from marketstrategyboard.markets import INSTRUMENTS, PAIRS

LOT = 100_000


def convert(amount: float, frm: str, to: str, prices: dict[str, float]) -> float | None:
    """Amount in currency `frm` -> currency `to`, using a pair that contains both. None if no route."""
    if frm == to:
        return amount
    if f"{to}{frm}" in prices:              # e.g. JPY -> GBP via GBPJPY: divide
        return amount / prices[f"{to}{frm}"]
    if f"{frm}{to}" in prices:              # e.g. EUR -> GBP via EURGBP: multiply
        return amount * prices[f"{frm}{to}"]
    for via in ("USD", "EUR"):              # two hops if needed
        mid = convert(amount, frm, via, prices) if via not in (frm, to) else None
        if mid is not None:
            out = convert(mid, via, to, prices)
            if out is not None:
                return out
    return None


def _price_currency(pair: str) -> str:
    i = INSTRUMENTS.get(pair)
    return i.currency if i else pair[3:]


def pip_value_per_lot(pair: str, account_currency: str, prices: dict[str, float]) -> float | None:
    """What one pip (FX) or point (indices, metals) is worth for one lot (FX: 100,000 units; a CFD: 1 unit)."""
    i = INSTRUMENTS.get(pair)
    lot, scale = (i.lot, i.scale) if i else (LOT, 1.0)
    return convert(lot * pip_size(pair) * scale, _price_currency(pair), account_currency, prices)


def plan(pair: str, direction: int, entry: float, stop: float, target: float, prices: dict[str, float],
         balance: float, risk_percent: float, account_currency: str) -> dict:
    """Everything a trader needs to place it: levels, pips, reward:risk, size and money."""
    pip = pip_size(pair)
    stop_pips = abs(entry - stop) / pip
    target_pips = abs(target - entry) / pip
    wrong_side = (stop - entry) * direction > 0 or (target - entry) * direction < 0
    risk_money = balance * risk_percent / 100
    value = pip_value_per_lot(pair, account_currency, prices)
    lots = risk_money / (stop_pips * value) if value and stop_pips > 0 else None
    out = {
        "entry": entry, "stop": stop, "target": target,
        "stop_pips": round(stop_pips, 1), "target_pips": round(target_pips, 1),
        "reward_risk": round(target_pips / stop_pips, 2) if stop_pips > 0 else None,
        "account_currency": account_currency, "risk_percent": risk_percent, "balance": balance,
        "risk_money": round(risk_money, 2),
        "pip_value_per_lot": None if value is None else round(value, 4),
        "lots": None if lots is None else round(lots, 2),
        "reward_money": None if lots is None else round(lots * target_pips * value, 2),
        "warning": None,
    }
    if wrong_side:
        out["warning"] = "The stop or target is on the wrong side of the entry (check the strategy's exits)."
    elif lots is None:
        out["warning"] = f"Can't convert {_price_currency(pair)} to {account_currency} for sizing."
    elif lots < 0.01:
        out["warning"] = "Below the usual minimum size (0.01 lots): the stop is wide for this risk."
    return out


def latest_prices(candles: dict) -> dict[str, float]:
    return {p: float(df["close"].iloc[-1]) for p, df in candles.items() if p in PAIRS and not df.empty
            and math.isfinite(df["close"].iloc[-1])}
