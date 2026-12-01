"""News from Market Mood Board: the mood on the candles (with the lag rule), filters, and chart stories."""

import numpy as np
import pandas as pd

from marketstrategyboard.engine.conditions import Condition
from marketstrategyboard.engine.registry import Evaluator
from marketstrategyboard.engine.resample import resample
from marketstrategyboard.news import NewsClient, stories_between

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
    from marketstrategyboard.engine.strategy import Strategy, uses_news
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
    from marketstrategyboard.news import event_minutes
    idx = pd.date_range("2026-03-03 13:00", periods=4, freq="15min", tz="UTC")
    ev = pd.DatetimeIndex([pd.Timestamp("2026-03-03 13:30", tz="UTC")]).as_unit("s")   # seconds, not ns
    m = event_minutes(idx, ev)
    assert list(m["news_event_to"]) == [30, 15, 0, float("nan")] or (
        list(m["news_event_to"][:3]) == [30, 15, 0] and np.isnan(m["news_event_to"].iloc[3]))
    assert np.isnan(m["news_event_since"].iloc[0]) and list(m["news_event_since"][2:]) == [0, 15]
    assert event_minutes(idx, None)["news_event_to"].isna().all()       # no calendar: unknown


def test_event_filter_is_ignored_without_a_calendar():
    from marketstrategyboard.engine.strategy import uses_news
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
    from marketstrategyboard.engine.strategy import uses_news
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
    from marketstrategyboard.news import one_per_story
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


# --- retail crowd (IG, Myfxbook via Market Mood Board) ---------------------------------------------------

def crowd_getter(rows_by_pair):
    def getter(path, params):
        if path == "/api/positioning/history":
            return {"rows": rows_by_pair.get(params["instrument"], [])}
        if path == "/api/history":
            return {"times": [], "mood": []}
        return {}
    return getter


def test_crowd_counts_from_the_reading_time_and_goes_stale():
    at = lambda h, m=0: (T0 + pd.Timedelta(hours=h, minutes=m)).isoformat()
    rows = {"EURUSD": [{"source": "ig", "at": at(0, 20), "long_pct": 72.0, "short_pct": 28.0},
                       {"source": "myfxbook", "at": at(0, 20), "long_pct": 40.0, "short_pct": 60.0}]}
    out = NewsClient(getter=crowd_getter(rows)).attach({"EURUSD": candles(n=4 * 4)}, STEP)["EURUSD"]
    # the 00:20 reading is first known by the candle closing at 00:30 (open 00:15)
    assert np.isnan(out["news_crowd_ig"][T0])
    assert out["news_crowd_ig"][T0 + pd.Timedelta(minutes=15)] == 22.0
    assert out["news_crowd_myfxbook"][T0 + pd.Timedelta(minutes=15)] == -10.0
    # 2 hours after the reading it still counts; after that it's stale (unknown), not frozen
    assert out["news_crowd_ig"][T0 + pd.Timedelta(hours=2, minutes=0)] == 22.0     # closes 02:15, age 1h55
    assert np.isnan(out["news_crowd_ig"][T0 + pd.Timedelta(hours=2, minutes=15)])  # closes 02:30, age 2h10


def test_crowd_flips_a_pair_listed_the_other_way_and_is_unknown_offline():
    rows = {"EURUSD": [{"source": "ig", "at": T0.isoformat(), "long_pct": 70.0, "short_pct": 30.0}]}
    assert NewsClient(getter=crowd_getter(rows)).crowd("EURUSD")["ig"].iloc[0] == 20.0
    inverse = {"JPYUSD": [{"source": "ig", "at": T0.isoformat(), "long_pct": 70.0, "short_pct": 30.0}]}
    got = NewsClient(getter=crowd_getter(inverse)).crowd("USDJPY")
    assert got["ig"].iloc[0] == -20.0 and "myfxbook" not in got       # 70% long JPYUSD = 30% long USDJPY
    offline = NewsClient().attach({"EURUSD": candles()}, STEP)["EURUSD"]
    assert offline["news_crowd_ig"].isna().all() and offline["news_crowd_myfxbook"].isna().all()


def test_crowd_filter_uses_both_sources_and_mirrors_for_sells():
    c = candles().assign(news_crowd_ig=[-30.0] * 8 + [np.nan] * 8,
                         news_crowd_myfxbook=[-10.0] * 4 + [np.nan] * 4 + [30.0] * 8)
    ev = Evaluator(c)
    buy = Condition.parse("Crowd.both below -15")          # both = average of whichever sources have a value
    b, s = buy.evaluate(ev), buy.mirrored().evaluate(ev)
    assert b.iloc[0] and b.iloc[5] and not b.iloc[10]       # -20 (both), -30 (IG only), +30 (Myfxbook only)
    assert s.iloc[10] and not s.iloc[0]                      # sells: crowd heavily long
    h = resample(c, "1h")
    assert h["news_crowd_myfxbook"].iloc[0] == -10.0        # the value known at the bar's close
    assert not Condition.parse("Crowd.both below -15").evaluate(Evaluator(candles())).any()   # no data: blocks


# --- Kept #126 / #127: attention and research data -------------------------------------------------------------

def research_getter(series: dict, trends: dict | None = None):
    """series: key -> [(date, value, available_at)]; trends: code -> [(available_at, attention)]."""
    def g(path, params):
        if path == "/api/research":
            pts = series.get(params["series"], [])
            return {"points": [{"date": d, "value": v, "available_at": a} for d, v, a in pts]}
        if path == "/api/trends":
            return {"points": [{"available_at": a, "attention": x} for a, x in (trends or {}).get(params["instrument"], [])]}
        if path == "/api/history":
            return {"times": [], "mood": []}
        return {"findings": [], "events": [], "weeks": [], "changes": [], "rows": []}
    return g


def test_research_columns_count_from_available_at():
    day = lambda i: (T0 - pd.Timedelta(days=400) + pd.Timedelta(days=i))         # noqa: E731
    vix = [(day(i).isoformat(), 10.0 + ((i + 1) % 7), (day(i) + pd.Timedelta(days=2)).isoformat()) for i in range(399)]
    vix.append((day(399).isoformat(), 99.0, "2026-03-02T01:00:00Z"))             # a spike, known at 01:00
    series = {"VIX": vix,
              "CURVE": [("2026-02-27", -0.1, "2026-03-01T00:00:00Z"), ("2026-03-01", 0.2, "2026-03-02T00:30:00Z")],
              "LT_EUR": [("2026-01-01", 3.4, "2026-02-15T00:00:00Z")], "LT_USD": [("2026-01-01", 4.2, "2026-02-15T00:00:00Z")]}
    df = NewsClient(getter=research_getter(series)).attach({"EURUSD": candles()}, STEP)["EURUSD"]
    assert df["news_vix"][pd.Timestamp("2026-03-02 00:30", tz="UTC")] < 100        # closes 00:45: spike not known yet
    assert df["news_vix"][pd.Timestamp("2026-03-02 00:45", tz="UTC")] == 100.0      # closes 01:00: top of its year
    assert df["news_curve"][pd.Timestamp("2026-03-02 00:00", tz="UTC")] == -0.1
    assert df["news_curve"][pd.Timestamp("2026-03-02 00:15", tz="UTC")] == 0.2      # closes 00:30
    assert (df["news_yield_diff"] == -0.8).all()                                    # EUR 3.4 - USD 4.2
    assert df["news_stress"].isna().all()                                           # no data: unknown, not 0


def test_attention_takes_the_busier_currency_and_drives_the_filter():
    trends = {"EUR": [("2026-03-01T00:00:00Z", 0.9)], "USD": [("2026-03-01T00:00:00Z", 1.2),
                                                             ("2026-03-02T02:00:00Z", 2.4)]}
    df = candles(n=4 * 4)
    out = NewsClient(getter=research_getter({}, trends)).attach({"EURUSD": df}, STEP)["EURUSD"]
    assert out["news_attention"][pd.Timestamp("2026-03-02 00:00", tz="UTC")] == 1.2
    assert out["news_attention"][pd.Timestamp("2026-03-02 01:45", tz="UTC")] == 2.4     # closes 02:00
    calm = Condition.parse("Attention.trends below 1.5").evaluate(Evaluator(out))
    assert calm[pd.Timestamp("2026-03-02 00:00", tz="UTC")] and not calm[pd.Timestamp("2026-03-02 02:00", tz="UTC")]
    assert str(Condition.parse("Attention.trends below 1.5").mirrored()) == "Attention().trends below 1.5"   # neutral


def test_wiki_attention_is_last_3_days_over_the_usual():
    days = pd.date_range("2025-12-01", periods=90, freq="D", tz="UTC")
    views = [100.0] * 87 + [300.0, 300.0, 300.0]
    series = {f"WIKI_{c}": [(d.isoformat(), v, (d + pd.Timedelta(days=2)).isoformat()) for d, v in zip(days, views)]
              for c in ("EUR",)}
    nc = NewsClient(getter=research_getter(series))
    assert nc.wiki_attention("EUR").iloc[-1] == 3.0
    assert nc.wiki_attention("USD") is None


# --- central bank decisions (Kept #146) ---------------------------------------------------------------------------

def test_decision_move_is_measured_after_the_hour_and_never_before():
    import numpy as np
    import pandas as pd
    from marketstrategyboard.news import decision_columns, decision_moves
    rng = np.random.default_rng(0)
    idx = pd.date_range("2024-01-01", periods=96 * 40, freq="15min", tz="UTC")
    price = 1.10 * np.exp(np.cumsum(rng.normal(0, 0.0004, len(idx))))
    t = pd.Timestamp("2024-02-01 14:00", tz="UTC")
    k = idx.get_loc(t)
    price[k:] *= 1.004                                       # a 0.4% jump in the first 15 minutes after the decision
    closes = pd.Series(price, index=idx + pd.Timedelta(minutes=15))          # indexed by CLOSE time
    dec = decision_moves([t], [0.25], closes)
    assert list(dec.index) == [t + pd.Timedelta(hours=1)] and dec["move"].iloc[0] > 3
    # a later decision's numbers can't change this one (only candles up to T + 1 h are used)
    later = closes.copy()
    later[later.index > t + pd.Timedelta(hours=1)] *= 1.05
    assert decision_moves([t], [0.25], later)["move"].iloc[0] == dec["move"].iloc[0]
    cols = decision_columns(closes.index, dec)
    known = closes.index
    before = known < t + pd.Timedelta(hours=1)
    assert np.isnan(cols["news_cb_move"][before]).all()                      # nothing before the hour has passed
    at = known.get_loc(t + pd.Timedelta(hours=1))
    assert cols["news_cb_move"][at] == dec["move"].iloc[0] and cols["news_cb_change"][at] == 0.25
    assert abs(cols["news_cb_days"][at] - 1 / 24) < 1e-3                   # rounded to 3 places
    stale = known > t + pd.Timedelta(days=90, hours=1)
    assert np.isnan(cols["news_cb_move"][stale]).all()


def test_pair_decisions_sign_the_quote_side():
    import numpy as np
    import pandas as pd
    from marketstrategyboard.news import NewsClient
    decs = {"EUR": [{"time": "2024-02-01T13:15:00Z", "change": 0.25}],
            "USD": [{"time": "2024-02-07T19:00:00Z", "change": 0.25}]}
    c = NewsClient(getter=lambda path, p: {"decisions": decs.get(p["currency"], [])})
    idx = pd.date_range("2024-01-01", periods=96 * 40, freq="15min", tz="UTC")
    closes = pd.Series(1.1 + 0.0001 * np.sin(np.arange(len(idx))), index=idx + pd.Timedelta(minutes=15))
    d = c.pair_decisions("EURUSD", closes)
    assert list(d["change"]) == [0.25, -0.25]                # a Fed hike is a cut for EURUSD's direction


def test_us_data_surprise_is_signed_for_the_pair_and_counts_after_the_first_hour():
    """Kept #149: a jobs report good for the dollar (payrolls beat, unemployment down) is + for USDJPY, - for EURUSD,
    absent for EURGBP; known from release + 1 hour, gone after 30 days."""
    rel = pd.Timestamp("2026-03-27 12:30", tz="UTC")
    hist = [{"series": "CES0000000001", "release": rel.isoformat(), "z": 2.0},
            {"series": "LNS14000000", "release": rel.isoformat(), "z": -1.0}]     # unemployment fell: good for USD

    def g(path, params):
        return {"history": hist} if path == "/api/surprises" else {}
    idx = pd.date_range(T0, periods=4 * 24 * 60, freq="15min", tz="UTC")
    rng = np.random.default_rng(3)

    def pair(jump):
        px = np.exp(np.cumsum(rng.normal(0, 0.0005, len(idx))))
        px[idx >= rel] *= jump
        return pd.DataFrame({"open": px, "high": px, "low": px, "close": px, "volume": 1}, index=idx)
    out = NewsClient(getter=g).attach({"USDJPY": pair(1.01), "EURUSD": pair(0.99), "EURGBP": pair(1.0)}, STEP)
    close = idx + STEP
    uj, eu = out["USDJPY"], out["EURUSD"]
    before = close < rel + pd.Timedelta(hours=1)
    assert uj["news_us_z"][before].isna().all()
    first = np.argmax(~before)
    assert uj["news_us_z"].iloc[first] == 1.5 and eu["news_us_z"].iloc[first] == -1.5      # mean of +2 and +1
    assert uj["news_us_move"].iloc[first] > 3 and eu["news_us_move"].iloc[first] < -3
    assert out["EURGBP"]["news_us_z"].isna().all()
    assert uj["news_us_days"][close > rel + pd.Timedelta(days=30, hours=1)].isna().all()


def test_leading_indicator_difference_is_base_minus_quote_once_known():
    """Kept #59: OECD leading indicators, base minus quote, from each value's available_at; NZD has none."""
    series = {"CLI_AUD": [("2026-01-01", 99.5, "2026-03-02T02:00:00Z")],
              "CLI_USD": [("2026-01-01", 100.9, "2026-03-02T01:00:00Z")]}
    out = NewsClient(getter=research_getter(series)).attach({"AUDUSD": candles(), "NZDUSD": candles()}, STEP)
    d = out["AUDUSD"]["news_cli_diff"]
    assert d[d.index + STEP < pd.Timestamp("2026-03-02 02:00", tz="UTC")].isna().all()
    assert d.iloc[-1] == -1.4
    assert out["NZDUSD"]["news_cli_diff"].isna().all()
