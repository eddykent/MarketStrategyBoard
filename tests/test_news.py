"""News from Market Mood Board: the mood on the candles (with the lag rule), filters, and chart stories."""

import numpy as np
import pandas as pd

from forexstrategyboard.engine.conditions import Condition
from forexstrategyboard.engine.registry import Evaluator
from forexstrategyboard.engine.resample import resample
from forexstrategyboard.news import NewsClient, stories_between

T0 = pd.Timestamp("2026-03-02 00:00", tz="UTC")
STEP = pd.Timedelta("15min")


def fake(moods: dict[str, list[float]], findings=None, start=T0):
    calls = []

    def getter(path, params):
        calls.append((path, params))
        if path == "/api/history":
            m = moods[params["instrument"]]
            return {"times": [(start + pd.Timedelta(hours=h)).isoformat() for h in range(len(m))], "mood": m}
        return {"findings": findings or []}
    return getter, calls


def candles(n=16, start=T0):
    idx = pd.date_range(start, periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=idx)


def test_pair_mood_is_base_minus_quote_and_respects_the_lag():
    getter, _ = fake({"EUR": [0.0, 0.5, 0.5, 0.5], "USD": [0.0, -0.2, -0.2, -0.2]})
    nc = NewsClient(getter=getter, lag_minutes=15)
    out = nc.attach({"EURUSD": candles()}, STEP)["EURUSD"]["news_mood"]
    # the 01:00 mood (0.7) is first usable by the candle closing at 01:15 (open 01:00): close - lag = 01:00
    assert out[pd.Timestamp("2026-03-02 00:45", tz="UTC")] == 0.0
    assert out[pd.Timestamp("2026-03-02 01:00", tz="UTC")] == 0.7
    no_lag = NewsClient(getter=getter, lag_minutes=0).attach({"EURUSD": candles()}, STEP)["EURUSD"]["news_mood"]
    assert no_lag[pd.Timestamp("2026-03-02 00:45", tz="UTC")] == 0.7      # closes at 01:00 exactly


def test_before_the_news_window_and_when_unreachable_it_is_unknown():
    getter, _ = fake({"EUR": [0.1, 0.1], "USD": [0.0, 0.0]}, start=T0 + pd.Timedelta(hours=2))
    out = NewsClient(getter=getter).attach({"EURUSD": candles()}, STEP)["EURUSD"]["news_mood"]
    assert out.iloc[:8].isna().all()
    offline = NewsClient()          # conftest: no real Market Mood Board in tests
    assert offline.attach({"EURUSD": candles()}, STEP)["EURUSD"]["news_mood"].isna().all()
    assert "not reachable" in offline.last_error


def test_mood_is_fetched_once_per_currency_and_cached():
    getter, calls = fake({"EUR": [0.1], "USD": [0.0], "JPY": [0.2]})
    nc = NewsClient(getter=getter)
    nc.attach({"EURUSD": candles(), "USDJPY": candles(), "EURJPY": candles()}, STEP)
    assert sorted(p["instrument"] for path, p in calls if path == "/api/history") == ["EUR", "JPY", "USD"]
    assert sorted(p["pair"] for path, p in calls if path == "/api/calendar") == ["EURJPY", "EURUSD", "USDJPY"]


def test_news_mood_filter_mirrors_for_sells_and_resamples():
    getter, _ = fake({"EUR": [0.0, 0.4, -0.4, -0.4], "USD": [0.0, 0.0, 0.0, 0.0]})
    df = NewsClient(getter=getter, lag_minutes=0).attach({"EURUSD": candles()}, STEP)["EURUSD"]
    cond = Condition.parse("NewsMood above 0.1")
    buy = cond.evaluate(Evaluator(df))
    sell = cond.mirrored().evaluate(Evaluator(df))
    assert str(cond.mirrored()) == "NewsMood() below -0.1"
    assert buy.sum() == 4 and sell.sum() > 0 and not (buy & sell).any()
    h = resample(df, "1h")
    assert h["news_mood"].iloc[1] == df["news_mood"].iloc[7]               # the value known at the bar's close


def test_without_news_the_filter_blocks():
    assert not Condition.parse("NewsMood above 0.1").evaluate(Evaluator(candles())).any()


def test_stories_carry_their_effect_and_time():
    findings = [{"available_at": "2026-03-02T01:05:00Z", "first_seen": "2026-03-02T01:05:00Z", "title": "Euro jumps",
                 "url": "u", "source": "s", "side": "base", "instrument": "EUR", "effect": 0.8, "neutral": 0.1,
                 "origin": "live"},
                {"first_seen": "2026-03-01T01:05:00Z", "title": "Old", "side": "quote", "effect": -0.2}]
    getter, _ = fake({}, findings)
    st = NewsClient(getter=getter).stories("EURUSD")
    assert st[0]["effect"] == 0.8 and st[0]["time"].startswith("2026-03-02T01:05")
    inside = stories_between(st, T0, T0 + pd.Timedelta(hours=4))
    assert [s["title"] for s in inside] == ["Euro jumps"]


def test_news_filters_are_ignored_without_news_and_say_so():
    from forexstrategyboard.engine.strategy import Strategy, uses_news
    idx = pd.date_range(T0, periods=200, freq="15min", tz="UTC")
    c = 1.1 + np.cumsum(np.random.default_rng(1).normal(0, 3e-4, 200))
    df = pd.DataFrame({"open": c, "high": c + 2e-4, "low": c - 2e-4, "close": c, "volume": 1}, index=idx)
    d = {"id": "n", "triggers": [{"name": "RSI low", "when": "RSI(14) crosses_below 40", "style": "reversal",
                       "mirror_name": "RSI high"}],
         "filters": [{"when": "NewsMood above 0.1", "timeframe": "same"}]}
    st = Strategy.from_dict(d)
    assert uses_news(st.filters[0].for_side(1)) and not uses_news(Condition.parse("RSI(14) above 50"))
    plain = Strategy.from_dict({**d, "filters": []}).run({"15m": df}, "15m", ["15m"])
    out = st.run({"15m": df}, "15m", ["15m"])                       # no news attached at all
    assert len(out) == len(plain) > 0
    f = out["components"].iloc[0][-1]
    assert f["passed"] and f["ignored"] == "no news"
    blocked = st.run({"15m": df.assign(news_mood=-0.5)}, "15m", ["15m"])   # news known and bad: blocks buys
    assert (blocked["direction"] < 0).all()


def test_minutes_to_and_since_releases_whatever_the_time_units():
    from forexstrategyboard.news import event_minutes
    idx = pd.date_range("2026-03-03 13:00", periods=4, freq="15min", tz="UTC")
    ev = pd.DatetimeIndex([pd.Timestamp("2026-03-03 13:30", tz="UTC")]).as_unit("s")   # seconds, not ns
    m = event_minutes(idx, ev)
    assert list(m["news_event_to"]) == [30, 15, 0, float("nan")] or (
        list(m["news_event_to"][:3]) == [30, 15, 0] and np.isnan(m["news_event_to"].iloc[3]))
    assert np.isnan(m["news_event_since"].iloc[0]) and list(m["news_event_since"][2:]) == [0, 15]
    assert event_minutes(idx, None)["news_event_to"].isna().all()       # no calendar: unknown


def test_event_filter_is_ignored_without_a_calendar():
    from forexstrategyboard.engine.strategy import uses_news
    assert uses_news(Condition.parse("Event.to above 60"))
    assert not Condition.parse("Event.to above 60").evaluate(Evaluator(candles())).any()   # NaN: the strategy ignores it


def cot_getter(index: dict[str, list[tuple[str, float]]]):
    """index: currency -> [(release time, cot_index)]"""
    def getter(path, params):
        if path == "/api/cot":
            return {"weeks": [{"available_at": t, "cot_index": v} for t, v in index.get(params["currency"], [])]}
        if path == "/api/history":
            return {"times": [], "mood": []}
        return {"findings": [], "events": []}
    return getter


def test_cot_counts_from_the_friday_release_and_is_base_minus_quote():
    days = pd.date_range("2026-03-02", periods=7 * 96, freq="15min", tz="UTC")           # Mon..Sun
    df = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}, index=days)
    g = cot_getter({"EUR": [("2026-02-27T20:30:00Z", 90.0), ("2026-03-06T20:30:00Z", 10.0)],
                    "USD": [("2026-02-27T20:30:00Z", 30.0), ("2026-03-06T20:30:00Z", 50.0)]})
    out = NewsClient(getter=g).attach({"EURUSD": df}, STEP)["EURUSD"]["news_cot"]
    assert out[pd.Timestamp("2026-03-06 20:00", tz="UTC")] == 60.0       # closes 20:15: last week's report
    assert out[pd.Timestamp("2026-03-06 20:15", tz="UTC")] == -40.0      # closes 20:30: the new release
    cond = Condition.parse("COT below -30")
    assert str(cond.mirrored()) == "COT() above 30"
    assert cond.evaluate(Evaluator(df.assign(news_cot=out))).sum() == out.lt(-30).sum() > 0


def test_cot_unknown_when_unreachable_or_one_side_missing():
    df = candles()
    assert NewsClient().attach({"EURUSD": df}, STEP)["EURUSD"]["news_cot"].isna().all()
    g = cot_getter({"EUR": [("2026-02-27T20:30:00Z", 90.0)]})
    assert NewsClient(getter=g).attach({"EURUSD": df}, STEP)["EURUSD"]["news_cot"].isna().all()
    from forexstrategyboard.engine.strategy import uses_news
    assert uses_news(Condition.parse("COT below -50"))


def test_rate_diff_is_base_minus_quote_from_the_day_after():
    def g(path, params):
        if path == "/api/rates":
            data = {"AUD": [("2026-03-01T00:00:00Z", 4.0), ("2026-03-03T00:00:00Z", 4.25)],
                    "JPY": [("2026-03-01T00:00:00Z", 1.0)]}[params["currency"]]
            return {"changes": [{"available_at": t, "rate": r} for t, r in data]}
        if path == "/api/history":
            return {"times": [], "mood": []}
        return {"findings": [], "events": [], "weeks": []}
    df = candles(n=4 * 24 * 2)                                           # 2 March 00:00 .. 3 March 23:45
    out = NewsClient(getter=g).attach({"AUDJPY": df}, STEP)["AUDJPY"]["news_rate_diff"]
    assert out[pd.Timestamp("2026-03-02 23:30", tz="UTC")] == 3.0       # closes 23:45: still the old rate
    assert out[pd.Timestamp("2026-03-02 23:45", tz="UTC")] == 3.25      # closes 00:00 on the 3rd
    cond = Condition.parse("RateDiff above 1")
    assert str(cond.mirrored()) == "RateDiff() below -1"
    assert cond.evaluate(Evaluator(df.assign(news_rate_diff=out))).all()


def test_news_clusters_consensus_for_a_pair_and_one_marker_per_story():
    from forexstrategyboard.news import one_per_story
    def g(path, params):
        if path == "/api/history":
            # EUR: good news (up 2, down 0); USD: bad news (up 0, down 1) -> EURUSD all one way
            h = {"EUR": ([0.5, 0.5], [2.0, 2.0], [0.0, 0.0], [3, 3]),
                 "USD": ([-0.2, 0.3], [0.0, 1.0], [1.0, 0.0], [2, 2])}[params["instrument"]]
            return {"times": [T0.isoformat(), (T0 + pd.Timedelta(hours=1)).isoformat()],
                    "mood": h[0], "up": h[1], "down": h[2], "active_stories": h[3]}
        return {"findings": [], "events": [], "weeks": [], "changes": []}
    df = NewsClient(getter=g, lag_minutes=0).attach({"EURUSD": candles()}, STEP)["EURUSD"]
    assert df["news_consensus"].iloc[0] == 1.0 and df["news_stories"].iloc[0] == 5
    later = df["news_consensus"][pd.Timestamp("2026-03-02 01:00", tz="UTC")]
    assert later == round(abs((2 + 0) - (0 + 1)) / 3, 3)                   # 2 up vs 1 down: 0.333
    cond = Condition.parse("NewsClusters.consensus above 0.6")
    assert str(cond.mirrored()) == str(cond)                                 # same for buys and sells
    assert cond.evaluate(Evaluator(df)).sum() == 3                           # candles closing by 00:45
    copies = [{"time": "2026-03-02T01:05:00+00:00", "title": "ECB holds - Reuters", "cluster": 7},
              {"time": "2026-03-02T01:00:00+00:00", "title": "ECB holds", "cluster": 7},
              {"time": "2026-03-02T02:00:00+00:00", "title": "Fed speaks", "cluster": 9}]
    assert [s["title"] for s in one_per_story(copies)] == ["Fed speaks", "ECB holds"]



def test_risk_gauge_on_every_pair():
    def g(path, params):
        if path == "/api/risk":
            return {"times": [T0.isoformat(), (T0 + pd.Timedelta(hours=1)).isoformat()], "risk": [0.4, -0.3]}
        if path == "/api/history":
            return {"times": [], "mood": []}
        return {"findings": [], "events": [], "weeks": [], "changes": []}
    out = NewsClient(getter=g, lag_minutes=0).attach({"AUDJPY": candles(), "EURUSD": candles()}, STEP)
    assert out["AUDJPY"]["news_risk"].iloc[0] == 0.4 and out["EURUSD"]["news_risk"].iloc[-1] == -0.3
    cond = Condition.parse("RiskMood above 0.1")
    assert str(cond.mirrored()) == "RiskMood() below -0.1"



def test_news_volume_ratio_spikes():
    n = 24 * 4
    times = [(T0 + pd.Timedelta(hours=h)).isoformat() for h in range(n)]
    eur = [1] * (n - 6) + [6] * 6            # a storm in the last six hours
    def g(path, params):
        if path == "/api/history":
            new = eur if params["instrument"] == "EUR" else [1] * n
            return {"times": times, "mood": [0.0] * n, "new_stories": new}
        return {"findings": [], "events": [], "weeks": [], "changes": [], "risk": [], "times": []}
    nc = NewsClient(getter=g)
    v = nc.pair_volume("EURUSD")
    assert abs(v.iloc[-1] - (6 * 6 + 6) / 12) < 1e-6 and abs(v.iloc[-7] - 1.0) < 1e-6
    assert str(Condition.parse("NewsVolume below 2").mirrored()) == "NewsVolume() below 2"
