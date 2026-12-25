#!/usr/bin/env python3
"""Tests for live-bar Kronos encoding and /kronos [symbol] in manifests/telegram/bot.py.

No database, no network: psycopg/requests are stubbed.

    python3 tests/test_kronos.py
"""
from datetime import datetime, timezone
import os
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "manifests" / "telegram"))

_psycopg = sys.modules.get("psycopg")
if _psycopg is None:
    _psycopg = types.ModuleType("psycopg")
    _psycopg.Error = type("Error", (Exception,), {})
    _psycopg.connect = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("no DB in kronos tests"))
    sys.modules["psycopg"] = _psycopg

_requests = sys.modules.get("requests")
if _requests is None:
    _requests = types.ModuleType("requests")
    _requests.RequestException = type("RequestException", (Exception,), {})
    _requests.post = _requests.get = lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("no network in kronos tests"))
    sys.modules["requests"] = _requests

os.environ.setdefault("TELEGRAM_BOT_TOKEN", "t")
os.environ.setdefault("TELEGRAM_CHAT_ID", "1")
os.environ.setdefault("PGPASSWORD", "x")

import bot  # noqa: E402
import router  # noqa: E402


class KronosEncodingTest(unittest.TestCase):
    def test_bars_to_input_shapes_and_bounds(self):
        bars = [
            (datetime(2026, 12, d, tzinfo=timezone.utc), 100.0 + d, 102.0 + d, 99.0 + d, 101.0 + d)
            for d in range(1, 21)
        ]
        payload = bot._kronos_bars_to_input(bars)
        self.assertEqual(len(payload["s1_ids"]), 1)
        self.assertEqual(len(payload["s1_ids"][0]), 128)
        self.assertEqual(len(payload["s2_ids"][0]), 128)
        self.assertEqual(len(payload["stamp"][0]), 128)
        self.assertEqual(len(payload["stamp"][0][0]), 5)
        for tok in payload["s1_ids"][0] + payload["s2_ids"][0]:
            self.assertIsInstance(tok, int)
            self.assertGreaterEqual(tok, 0)
            self.assertLessEqual(tok, 1023)

    def test_kronos_in_arg_commands_not_hijacked(self):
        self.assertIn("kronos", router.ARG_COMMANDS)
        self.assertIsNone(router.symbol_from_args("kronos", "pltr", lambda q: "PLTR"))

    def test_cmd_kronos_uses_live_bars_and_posts_to_endpoint(self):
        bars = [
            (datetime(2026, 12, 24, tzinfo=timezone.utc), 205.0, 210.0, 204.0, 208.16),
        ]
        posted = []

        class FakeResp:
            def raise_for_status(self):
                pass

            def json(self):
                # 3D [1, 128, 8] where upper half > lower half -> bullish
                return {
                    "s1_logits": [[[-0.5, -0.4, -0.3, -0.2, 0.4, 0.5, 0.6, 0.7]]],
                    "s2_logits": [[[0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]]],
                }

        orig_fetch = bot._fetch_kronos_bars
        orig_lookup = bot.symbol_lookup
        orig_post = bot.requests.post
        try:
            bot._fetch_kronos_bars = lambda sym: bars if sym == "PLTR" else []
            bot.symbol_lookup = lambda q: "PLTR" if q.lower() == "pltr" else None
            bot.requests.post = lambda url, json=None, timeout=None: (posted.append((url, json)), FakeResp())[1]
            out = bot.cmd_kronos("/kronos pltr")
        finally:
            bot._fetch_kronos_bars = orig_fetch
            bot.symbol_lookup = orig_lookup
            bot.requests.post = orig_post

        self.assertIn("<b>PLTR</b>", out)
        self.assertIn("208.16", out)
        self.assertIn("bullish", out)
        self.assertNotIn("demo input", out.lower())
        self.assertEqual(len(posted), 1)
        self.assertEqual(len(posted[0][1]["s1_ids"][0]), 128)


if __name__ == "__main__":
    unittest.main()
