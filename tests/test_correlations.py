"""Correlations and lead-lag: a planted lead is found; noise is not called notable."""

import numpy as np
import pandas as pd

from marketstrategyboard.correlations import corrected_threshold, lead_lag, matrix


def test_planted_lead_is_found_and_noise_is_not_notable():
    rng = np.random.default_rng(5)
    n = 3000
    a = rng.normal(0, 1, n)
    b = 0.5 * np.concatenate([[0], a[:-1]]) + rng.normal(0, 1, n)     # B follows A one candle later
    c = rng.normal(0, 1, n)
    rets = pd.DataFrame({"AAA": a, "BBB": b, "CCC": c})
    ll = lead_lag(rets, max_lag=2, top=50)
    assert (ll[0]["leader"], ll[0]["follower"], ll[0]["lag"], ll[0]["notable"]) == ("AAA", "BBB", 1, True)
    assert not any(d["notable"] for d in ll if "CCC" in (d["leader"], d["follower"]))
    assert abs(matrix(rets).loc["AAA", "CCC"]) < 0.05


def test_corrected_threshold_grows_with_the_number_of_tests():
    assert corrected_threshold(3000, 1) < corrected_threshold(3000, 100) < corrected_threshold(3000, 2268)
    assert abs(corrected_threshold(10_000, 1) * 100 - 1.96) < 0.2       # one test: about 1.96 / sqrt(n)
