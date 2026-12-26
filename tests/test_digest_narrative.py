#!/usr/bin/env python3
"""Digest v9: the optional AI summary section (ML-7a). No network, no DB.

    python3 tests/test_digest_narrative.py
"""
import os
import sys
import types
import unittest
from pathlib import Path

pg = types.ModuleType("psycopg")
pg.Error = type("Error", (Exception,), {})
sys.modules["psycopg"] = pg
req_mod = sys.modules.setdefault("requests", types.ModuleType("requests"))
if not hasattr(req_mod, "RequestException"):
    req_mod.RequestException = type("RequestException", (Exception,), {})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "manifests" / "telegram"))
import digest  # noqa: E402


class Cur:
    def __init__(self, row=None, exc=None):
        self.row, self.exc, self.sql = row, exc, []

    def execute(self, sql, args=()):
        self.sql.append((sql, args))
        if self.exc:
            raise self.exc

    def fetchone(self):
        return self.row


class Narrative(unittest.TestCase):
    def setUp(self):
        os.environ["DIGEST_NARRATIVE"] = "1"

    def tearDown(self):
        os.environ.pop("DIGEST_NARRATIVE", None)

    def test_ok_note_is_returned_and_only_status_ok_is_queried(self):
        cur = Cur(("Nifty 50 fell 1.21%.",))
        self.assertEqual(digest.narrative(cur), "Nifty 50 fell 1.21%.")
        self.assertIn("status = 'ok'", cur.sql[0][0])

    def test_switched_off_means_no_query_at_all(self):
        os.environ["DIGEST_NARRATIVE"] = "0"
        cur = Cur(("x",))
        self.assertIsNone(digest.narrative(cur))
        self.assertEqual(cur.sql, [])

    def test_missing_note_or_table_is_silent(self):
        self.assertIsNone(digest.narrative(Cur(None)))
        UndefinedTable = type("UndefinedTable", (pg.Error,), {})   # psycopg.errors.UndefinedTable
        self.assertIsNone(digest.narrative(Cur(exc=UndefinedTable('relation "llm_narratives" does not exist'))))

    def test_other_db_errors_still_raise(self):
        other = pg.Error("connection lost")
        with self.assertRaises(pg.Error):
            digest.narrative(Cur(exc=other))


PHONE_WIDTH = 38   # widest <pre> line a phone shows without wrapping


class FactsBlock(unittest.TestCase):
    """The FX/sentiment/flows table must stay phone-width: kv() pads every
    line to the longest key, so one long label wraps the whole block."""

    ROWS = ([("USD/INR", None, 96.7812), ("EUR/USD", None, 1.0845)],
            -0.123, [("DII", 112345.0), ("FII", -98765.0)])

    def test_fits_a_phone_and_explains_the_sentiment_scale(self):
        import html
        import re
        block = digest.facts_block(*self.ROWS)
        self.assertIn("FinBERT", block[1])          # derivation shown to the user
        for part in re.findall(r"<pre>(.*?)</pre>", block[0], re.S):
            for line in html.unescape(part).split("\n"):
                self.assertLessEqual(len(line), PHONE_WIDTH, line)

    def test_no_facts_no_block_and_no_legend_without_a_gauge(self):
        self.assertEqual(digest.facts_block([], None, []), [])
        self.assertEqual(len(digest.facts_block(self.ROWS[0], None, [])), 1)


class SendRetry(unittest.TestCase):
    """Regression (2026-12-25): 5-min api.telegram.org blip dropped digest; retry transient errors."""

    def setUp(self):
        os.environ["TELEGRAM_BOT_TOKEN"] = "tok"
        os.environ["TELEGRAM_CHAT_ID"] = "12345"
        self._orig_post = getattr(digest.requests, "post", None)

    def tearDown(self):
        os.environ.pop("TELEGRAM_BOT_TOKEN", None)
        os.environ.pop("TELEGRAM_CHAT_ID", None)
        if self._orig_post is None:
            if hasattr(digest.requests, "post"):
                delattr(digest.requests, "post")
        else:
            digest.requests.post = self._orig_post

    @staticmethod
    def _resp(code, ok=True, text=""):
        return types.SimpleNamespace(status_code=code, text=text, json=lambda: {"ok": ok})

    def test_retries_on_network_error_then_succeeds(self):
        calls, slept = [], []

        def fake_post(url, json, timeout):
            calls.append(1)
            if len(calls) < 3:
                raise digest.requests.RequestException("ConnectionError")
            return self._resp(200, True)

        digest.requests.post = fake_post
        self.assertTrue(digest.send("hi", waits=(5, 15), sleep=slept.append))
        self.assertEqual(len(calls), 3)
        self.assertEqual(slept, [5, 15])

    def test_retries_on_http_502_and_429(self):
        resps = iter([self._resp(502, False, "bad gw"), self._resp(429, False, "rate"), self._resp(200, True)])
        slept = []
        digest.requests.post = lambda url, json, timeout: next(resps)
        self.assertTrue(digest.send("hi", waits=(1, 2), sleep=slept.append))
        self.assertEqual(slept, [1, 2])

    def test_does_not_retry_http_403_blocked_user(self):
        calls, slept = [], []

        def fake_post(url, json, timeout):
            calls.append(1)
            return self._resp(403, False, "Forbidden: bot was blocked")

        digest.requests.post = fake_post
        self.assertFalse(digest.send("hi", waits=(5, 15), sleep=slept.append))
        self.assertEqual(len(calls), 1)
        self.assertEqual(slept, [])

    def test_returns_false_after_exhausting_retries(self):
        slept = []

        def fake_post(url, json, timeout):
            raise digest.requests.RequestException("ReadTimeout")

        digest.requests.post = fake_post
        self.assertFalse(digest.send("hi", waits=(2, 4), sleep=slept.append))
        self.assertEqual(slept, [2, 4])


if __name__ == "__main__":
    unittest.main(verbosity=1)
