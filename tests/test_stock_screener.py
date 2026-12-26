"""Hermetic unit tests for stock_screener.py live-price value repricing.

    python3 tests/test_stock_screener.py
"""
import sys
import types
import unittest
from pathlib import Path

try:
    import pandas  # noqa: F401
except ImportError as exc:
    print(f"SKIP: {exc}")
    sys.exit(0)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "manifests" / "stock-screener" / "scripts"))

psycopg = types.ModuleType("psycopg")
psycopg.connect = lambda **kw: None
psycopg.OperationalError = Exception
sys.modules["psycopg"] = psycopg

import stock_screener as sc  # noqa: E402


class LiveValueRepricingTest(unittest.TestCase):
    def test_same_price_is_identity(self):
        f = {"pe": 20.0, "pb": 3.0, "ev_ebitda": 12.0, "market_cap": 1000.0,
             "total_debt": 500.0, "cash_and_equivalents": 100.0}
        self.assertEqual(sc.reprice_ratios(f, 100.0, 100.0), f)

    def test_rally_scales_pe_pb_mcap_and_ev_ebitda_properly(self):
        # Equity 1000 + net_debt (500 - 100 = 400) => EV_snap = 1400.
        # Stock rallies +20% (100 -> 120): mcap 1200, EV_live = 1600 (scale 1600/1400).
        f = {"pe": 20.0, "pb": 3.0, "ev_ebitda": 14.0, "market_cap": 1000.0,
             "total_debt": 500.0, "cash_and_equivalents": 100.0, "fcf": 50.0}
        out = sc.reprice_ratios(f, 120.0, 100.0)
        self.assertAlmostEqual(out["pe"], 24.0, places=6)
        self.assertAlmostEqual(out["pb"], 3.6, places=6)
        self.assertAlmostEqual(out["market_cap"], 1200.0, places=6)
        self.assertAlmostEqual(out["ev_ebitda"], 16.0, places=6)  # 14 * (1600 / 1400)
        # FCF yield automatically drops from 50/1000 = 5.0% to 50/1200 = 4.167%
        self.assertAlmostEqual(out["fcf"] / out["market_cap"], 50.0 / 1200.0, places=6)

    def test_ev_ebitda_falls_back_to_k_without_mcap(self):
        f = {"pe": 15.0, "ev_ebitda": 10.0}
        out = sc.reprice_ratios(f, 90.0, 100.0)
        self.assertAlmostEqual(out["pe"], 13.5, places=6)
        self.assertAlmostEqual(out["ev_ebitda"], 9.0, places=6)

    def test_guards_against_missing_negative_or_extreme_jumps(self):
        f = {"pe": -5.0, "pb": 2.0, "ev_ebitda": 8.0, "market_cap": 500.0}
        self.assertEqual(sc.reprice_ratios(f, None, 100.0), f)
        self.assertEqual(sc.reprice_ratios(f, 100.0, 0.0), f)
        self.assertEqual(sc.reprice_ratios(f, 600.0, 100.0), f)   # k=6 > 5.0 clamped
        self.assertEqual(sc.reprice_ratios(f, 10.0, 100.0), f)    # k=0.1 < 0.2 clamped
        # Negative P/E is left untouched while positive P/B scales
        out = sc.reprice_ratios(f, 110.0, 100.0)
        self.assertEqual(out["pe"], -5.0)
        self.assertAlmostEqual(out["pb"], 2.2, places=6)

    def test_ratio_snap_sql_is_hypertable_bounded(self):
        self.assertIn("ts >=", sc.RATIO_SNAP_SQL)
        self.assertEqual(sc.RATIO_SNAP_SQL.count("ts >="), 3)


if __name__ == "__main__":
    unittest.main()
