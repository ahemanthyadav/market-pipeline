#!/usr/bin/env python3
"""Tests for manifests/telegram/openbb_cmd.py and the /openbb command in bot.py.

No database, no network: openbb-api HTTP calls and bot's psycopg/requests are
stubbed (test_multiuser.py pattern).

    python3 tests/test_openbb.py
"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "manifests" / "telegram"))

# Stub requests before importing openbb_cmd / bot (hermetic, no network).
_requests = sys.modules.get("requests")
if _requests is None:
    _requests = types.ModuleType("requests")
    _requests.RequestException = type("RequestException", (Exception,), {})
    _requests.post = _requests.get = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("no network in openbb tests"))
    sys.modules["requests"] = _requests

import openbb_cmd  # noqa: E402
import router  # noqa: E402
import stocks  # noqa: E402


class FakeResponse:
    def __init__(self, payload, status_err=None):
        self._payload = payload
        self._status_err = status_err

    def raise_for_status(self):
        if self._status_err:
            raise self._status_err

    def json(self):
        return self._payload


def install_fake_http(handler):
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params, timeout))
        return handler(url, params)

    openbb_cmd.requests.get = fake_get
    return calls


SAMPLE_QUOTE = {
    "symbol": "AAPL",
    "name": "Apple Inc.",
    "exchange": "NASDAQ-GS",
    "sector": "Technology",
    "industry": "Computer Manufacturing",
    "last_price": 338.21,
    "change": 0.45,
    "change_percent": 0.0013,
    "prev_close": 328.73,
    "open": 339.00,
    "high": 338.60,
    "low": 326.33,
    "year_low": 243.42,
    "year_high": 360.83,
    "market_cap": 4908389792320.0,
    "dividend_yield": 0.0033,
    "bid": 338.00,
    "ask": 338.50,
    "volume": 46800340.0,
}

SAMPLE_PROFILE = {
    "symbol": "AAPL",
    "name": "Apple Inc.",
    "exchange": "NASDAQ-GS",
    "sector": "Technology",
    "industry": "Computer Manufacturing",
    "long_description": "Apple designs consumer electronics.",
    "employees": 164000,
    "company_url": "https://apple.com",
}

SAMPLE_NEWS = [
    {
        "title": "Apple's newest iPhone could kick off a big upgrade cycle",
        "date": "2026-12-18T00:00:00",
    }
]


class PriceTest(unittest.TestCase):
    def test_price_returns_formatted_line(self):
        calls = install_fake_http(lambda u, p: FakeResponse({"results": [SAMPLE_QUOTE]}))
        out = openbb_cmd.price("AAPL")
        self.assertIn("<b>AAPL</b>", out)
        self.assertIn("last 338.21", out)
        self.assertIn("change 0.45 (+0.1%)", out)
        self.assertIn("market cap 4.91T", out)
        self.assertTrue(calls[0][0].endswith("/api/v1/nasdaq/equity/quote"))
        self.assertEqual(calls[0][1], {"symbol": "AAPL"})

    def test_price_empty_results(self):
        install_fake_http(lambda u, p: FakeResponse({"results": []}))
        self.assertEqual(openbb_cmd.price("ZZZZ"), "No quote for <b>ZZZZ</b>.")

    def test_price_openbb_error(self):
        def boom(u, p):
            raise RuntimeError("openbb-api is down")
        install_fake_http(boom)
        out = openbb_cmd.price("AAPL")
        self.assertIn("OpenBB quote failed for <b>AAPL</b>", out)
        self.assertIn("RuntimeError", out)


class QuoteTest(unittest.TestCase):
    def test_quote_returns_full_detail(self):
        install_fake_http(lambda u, p: FakeResponse({"results": [SAMPLE_QUOTE]}))
        out = openbb_cmd.quote("AAPL")
        self.assertIn("<b>AAPL</b>", out)
        self.assertIn("bid 338.00 / ask 338.50", out)
        self.assertIn("volume 46,800,340", out)
        self.assertIn("div yield +0.33%", out)

    def test_quote_empty_results(self):
        install_fake_http(lambda u, p: FakeResponse({"results": []}))
        self.assertEqual(openbb_cmd.quote("ZZZZ"), "No quote for <b>ZZZZ</b>.")


class NewsTest(unittest.TestCase):
    def test_news_returns_headlines(self):
        calls = install_fake_http(lambda u, p: FakeResponse({"results": SAMPLE_NEWS}))
        out = openbb_cmd.news("AAPL")
        self.assertIn("<b>AAPL</b>", out)
        self.assertIn("recent company news:", out)
        self.assertIn("iPhone could kick off", out)
        self.assertIn("18 Dec", out)
        self.assertTrue(calls[0][0].endswith("/api/v1/news/company"))
        self.assertEqual(calls[0][1], {"provider": "nasdaq", "symbol": "AAPL", "limit": 5})

    def test_news_empty_results(self):
        install_fake_http(lambda u, p: FakeResponse({"results": []}))
        self.assertEqual(openbb_cmd.news("ZZZZ"), "No news for <b>ZZZZ</b>.")


class ProfileTest(unittest.TestCase):
    def test_profile_returns_company_details(self):
        calls = install_fake_http(lambda u, p: FakeResponse({"results": [SAMPLE_PROFILE]}))
        out = openbb_cmd.profile("AAPL")
        self.assertIn("<b>AAPL</b>", out)
        self.assertIn("Apple Inc.", out)
        self.assertIn("sector Technology", out)
        self.assertIn("employees 164,000", out)
        self.assertIn("about: Apple designs consumer electronics.", out)
        self.assertTrue(calls[0][0].endswith("/api/v1/nasdaq/equity/profile"))

    def test_profile_empty_results(self):
        install_fake_http(lambda u, p: FakeResponse({"results": []}))
        self.assertEqual(openbb_cmd.profile("ZZZZ"), "No profile for <b>ZZZZ</b>.")


class UsageTest(unittest.TestCase):
    def test_usage_mentions_all_subcommands(self):
        out = openbb_cmd.usage()
        for sub in ("price", "quote", "news", "profile"):
            self.assertIn(sub, out)
        self.assertIn("TimescaleDB", out)
        self.assertIn("OpenBB API", out)


class RouterRegressionTest(unittest.TestCase):
    """Regression: /openbb takes stock arguments and must never be hijacked to /stock."""

    def test_openbb_in_arg_commands(self):
        self.assertIn("openbb", router.ARG_COMMANDS)

    def test_symbol_from_args_does_not_hijack_openbb(self):
        lookup = lambda q: "PLTR" if "pltr" in q.lower() else None
        self.assertIsNone(router.symbol_from_args("openbb", "news pltr", lookup))
        self.assertIsNone(router.symbol_from_args("openbb", "pltr", lookup))
        self.assertIsNone(router.symbol_from_args("openbb", "quote pltr", lookup))
        # Sanity: no-arg commands still reroute
        self.assertEqual(router.symbol_from_args("status", "pltr", lookup), "PLTR")


class StocksFormattingTest(unittest.TestCase):
    def test_px_and_pct(self):
        self.assertEqual(stocks.px(338.21), "338.21")
        self.assertEqual(stocks.pct(0.0013), "+0.1%")
        self.assertEqual(stocks.big(4908389792320.0), "4.91T")
        self.assertEqual(stocks.num(164000, 0), "164,000")


# ---------------------------------------------------------------- cmd_openbb routing

class CmdRoutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os as _os
        _psycopg = types.ModuleType("psycopg")

        class _PgError(Exception):
            pass

        _psycopg.Error = _PgError
        _psycopg.connect = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("no DB in cmd routing tests"))
        sys.modules.setdefault("psycopg", _psycopg)
        _os.environ.update(TELEGRAM_BOT_TOKEN="t", TELEGRAM_CHAT_ID="1",
                           PGPASSWORD="x")
        import bot  # noqa: E402
        cls.bot = bot

    def setUp(self):
        self.calls = []
        self._orig = {
            "symbol_lookup": self.bot.symbol_lookup,
            "usage": openbb_cmd.usage,
            "price": openbb_cmd.price,
            "quote": openbb_cmd.quote,
            "news": openbb_cmd.news,
            "profile": openbb_cmd.profile,
        }
        self.bot.symbol_lookup = lambda text: self._lookup(text)
        openbb_cmd.usage = lambda: "USAGE"
        openbb_cmd.price = lambda sym: self.calls.append(("price", sym)) or "PRICED"
        openbb_cmd.quote = lambda sym: self.calls.append(("quote", sym)) or "QUOTED"
        openbb_cmd.news = lambda sym: self.calls.append(("news", sym)) or "NEWSED"
        openbb_cmd.profile = lambda sym: self.calls.append(("profile", sym)) or "PROFILED"

    def tearDown(self):
        self.bot.symbol_lookup = self._orig["symbol_lookup"]
        openbb_cmd.usage = self._orig["usage"]
        openbb_cmd.price = self._orig["price"]
        openbb_cmd.quote = self._orig["quote"]
        openbb_cmd.news = self._orig["news"]
        openbb_cmd.profile = self._orig["profile"]

    def _lookup(self, text):
        return {"apple": "AAPL", "tsla": "TSLA", "pltr": "PLTR"}.get(text.lower())

    def test_no_subcommand_returns_usage(self):
        self.assertEqual(self.bot.cmd_openbb("/openbb"), "USAGE")

    def test_bare_symbol_dispatches_to_price(self):
        self.assertEqual(self.bot.cmd_openbb("/openbb pltr"), "PRICED")
        self.assertEqual(self.calls, [("price", "PLTR")])

    def test_price_resolves_name_through_lookup(self):
        out = self.bot.cmd_openbb("/openbb price apple")
        self.assertEqual(out, "PRICED")
        self.assertEqual(self.calls, [("price", "AAPL")])

    def test_quote_resolves_name_through_lookup(self):
        out = self.bot.cmd_openbb("/openbb quote tsla")
        self.assertEqual(out, "QUOTED")
        self.assertEqual(self.calls, [("quote", "TSLA")])

    def test_unresolved(self):
        self.assertEqual(self.bot.cmd_openbb("/openbb price nosuchsymbol"),
                         "Couldn't resolve <code>nosuchsymbol</code> to a symbol. "
                         "Try a US ticker like AAPL, e.g. <code>/openbb AAPL</code>.")

    def test_indian_symbol_falls_back_to_stock(self):
        self.bot.symbol_lookup = lambda text: "RELIANCE.NS"
        out = self.bot.cmd_openbb("/openbb price reliance")
        self.assertIn("RELIANCE.NS is an Indian stock", out)
        self.assertIn("/stock RELIANCE.NS", out)

    def test_news_and_profile_dispatch(self):
        self.assertEqual(self.bot.cmd_openbb("/openbb news apple"), "NEWSED")
        self.assertEqual(self.calls, [("news", "AAPL")])
        self.assertEqual(self.bot.cmd_openbb("/openbb profile apple"), "PROFILED")
        self.assertEqual(self.calls, [("news", "AAPL"), ("profile", "AAPL")])

    def test_unknown_subcommand_returns_usage(self):
        self.assertEqual(self.bot.cmd_openbb("/openbb frobnicate AAPL"), "USAGE")


if __name__ == "__main__":
    unittest.main()
