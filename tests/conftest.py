import urllib.error

import pytest


@pytest.fixture(autouse=True)
def no_real_news(monkeypatch):
    """Tests never reach a real Market Mood Board (it may be running on this PC): news is 'not reachable'
    unless a test passes its own getter to NewsClient."""
    def offline(self, path, params):
        raise urllib.error.URLError("tests are offline")
    monkeypatch.setattr("marketstrategyboard.news.NewsClient._http_get", offline)
