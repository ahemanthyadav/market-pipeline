#!/usr/bin/env python3
"""pipeline-health v6 additions: the AI-note feed and the gateway probe. No network, no DB.

    python3 tests/test_health.py
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path

sys.modules.setdefault("psycopg", types.ModuleType("psycopg"))
spec = importlib.util.spec_from_file_location(
    "health", Path(__file__).resolve().parent.parent / "manifests" / "health" / "pipeline-health.py")
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


class Resp:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Health(unittest.TestCase):
    def test_ai_note_feed_counts_only_passed_notes(self):
        feed = {f[0]: f for f in h.FEEDS}["llm_narrative"]
        self.assertIn("status = 'ok'", feed[1])
        self.assertGreater(feed[3], 48)          # one missed day must not page

    def test_gateway_probe(self):
        self.assertTrue(h.gateway_ok("u", lambda url, timeout: Resp(200)))
        self.assertFalse(h.gateway_ok("u", lambda url, timeout: Resp(503)))

        def down(url, timeout):
            raise OSError("connection refused")
        self.assertFalse(h.gateway_ok("u", down))

    def test_gateway_upsert_keeps_last_good_time_on_failure(self):
        self.assertIn("COALESCE(EXCLUDED.last_data_ts, pipeline_heartbeat.last_data_ts)", h.GATEWAY_UPSERT)


    # v7 (2026-12-24 incident)
    def test_fundamentals_freshness_uses_job_runs_not_period_dates(self):
        feed = {f[0]: f for f in h.FEEDS}["stock_fundamentals"]
        self.assertIn("job_runs", feed[1])
        self.assertIn("'stock-fundamentals'", feed[1])
        self.assertNotIn("max(ts) FROM stock_fundamentals", feed[1])

    def test_new_feeds_present_and_time_bounded(self):
        feeds = {f[0]: f for f in h.FEEDS}
        for name in ("headline_embeddings", "factor_returns", "prediction_outcomes"):
            self.assertIn(name, feeds)
            self.assertIn("ts >= now() - interval", feeds[name][1])   # AGENTS rule 9

    def test_outcomes_use_resolved_at_and_factors_allow_publication_lag(self):
        feeds = {f[0]: f for f in h.FEEDS}
        self.assertIn("resolved_at", feeds["prediction_outcomes"][1])
        self.assertGreaterEqual(feeds["factor_returns"][3], 75 * 24)

    def test_feed_names_unique(self):
        names = [f[0] for f in h.FEEDS]
        self.assertEqual(len(names), len(set(names)))

    def test_abandoned_sweep_outlives_longest_deadline(self):
        self.assertGreater(h.ABANDONED_HOURS, 9)           # stock-fundamentals deadline 32400 s
        self.assertIn("status = 'running'", h.SWEEP_ABANDONED)
        self.assertIn("status = 'fail'", h.SWEEP_ABANDONED)

    def test_openbb_feeds_present_and_use_job_runs(self):
        feeds = {f[0]: f for f in h.FEEDS}
        for name in ("openbb_bls", "openbb_cftc", "openbb_deribit", "openbb_finra",
                     "openbb_jodi", "openbb_tmx", "openbb_uscongress", "openbb_usda",
                     "openbb_ustreasury"):
            self.assertIn(name, feeds)
            self.assertIn("job_runs", feeds[name][1])
            self.assertEqual(feeds[name][3], 96)


if __name__ == "__main__":
    unittest.main(verbosity=1)
