"""Hermetic tests for predictions.py, earnings_calendar.py, accuracy_check.py.

    python3 tests/test_feature_jobs.py

mdjob/yfinance/urllib targets are stubbed before import (house convention);
what is under test: rule-9 bounds on every hypertable SQL, the yfinance
calendar-shape handling, the Stooq CSV parse, and the horizon constants.
"""
import sys
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "manifests" / "stock-screener" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "manifests" / "_common"))

# psycopg stub BEFORE mdjob import (house convention)
psycopg = types.ModuleType("psycopg")
psycopg.connect = lambda **kw: None
psycopg.Error = Exception
sys.modules["psycopg"] = psycopg

# yfinance stub BEFORE earnings_calendar import
yf_stub = types.ModuleType("yfinance")


class _Ticker:
    calendar = {}

    def __init__(self, symbol):
        self.symbol = symbol
        self.calendar = _Ticker.calendar


yf_stub.Ticker = _Ticker
sys.modules["yfinance"] = yf_stub

import accuracy_check  # noqa: E402
import earnings_calendar  # noqa: E402
import predictions  # noqa: E402


class PredictionsTest(unittest.TestCase):
    def test_horizons_and_benchmarks(self):
        self.assertEqual(predictions.HORIZONS, (30, 91, 182))
        self.assertEqual(predictions.BENCH["SP500"], "^GSPC")
        self.assertEqual(predictions.BENCH["NIFTY500"], "^CRSLDX")

    def test_every_hypertable_sql_is_bounded(self):
        for name in ("SNAP_SCORES_SQL", "SNAP_VAL_SQL", "PX_AT_SQL",
                     "BENCH_AT_SQL"):
            sql = getattr(predictions, name)
            self.assertIn("ts >=", sql, name)

    def test_resolution_date_math(self):
        ts = datetime(2026, 9, 1, tzinfo=timezone.utc)
        self.assertEqual(ts + timedelta(days=30),
                         datetime(2026, 10, 1, tzinfo=timezone.utc))


class EarningsCalendarTest(unittest.TestCase):
    def setUp(self):
        _Ticker.calendar = {}

    def test_dict_shape_future_dates_only(self):
        today = datetime.now(timezone.utc).date()
        _Ticker.calendar = {"Earnings Date": [today + timedelta(days=5),
                                              today - timedelta(days=5)]}
        self.assertEqual(earnings_calendar.next_dates("AAPL"),
                         [today + timedelta(days=5)])

    def test_empty_calendar_is_a_skip(self):
        _Ticker.calendar = {}
        self.assertEqual(earnings_calendar.next_dates("AAPL"), [])

    def test_dedupes_and_sorts(self):
        today = datetime.now(timezone.utc).date()
        d1, d2 = today + timedelta(days=9), today + timedelta(days=2)
        _Ticker.calendar = {"Earnings Date": [d1, d2, d2]}
        self.assertEqual(earnings_calendar.next_dates("X"), [d2, d1])


class AccuracyCheckTest(unittest.TestCase):
    @staticmethod
    def _with_body(body):
        def fake_urlopen(req, timeout=0):
            class R:
                @staticmethod
                def read():
                    return body
            return R()
        return fake_urlopen

    def test_fred_csv_parse_skips_holiday_dots(self):
        body = b"DATE,SP500\n2026-10-22,7663.43\n2026-10-23,.\n2026-10-24,7623.68\n"
        orig = accuracy_check.urllib.request.urlopen
        accuracy_check.urllib.request.urlopen = self._with_body(body)
        try:
            out = accuracy_check.fred_sp500()
        finally:
            accuracy_check.urllib.request.urlopen = orig
        self.assertEqual(out[date(2026, 10, 22)], 7663.43)
        self.assertNotIn(date(2026, 10, 23), out)
        self.assertEqual(len(out), 2)

    def test_fred_network_failure_is_empty(self):
        def boom(req, timeout=0):
            raise OSError("no route")
        orig = accuracy_check.urllib.request.urlopen
        accuracy_check.urllib.request.urlopen = boom
        try:
            self.assertEqual(accuracy_check.fred_sp500(), {})
        finally:
            accuracy_check.urllib.request.urlopen = orig

    def test_internal_sqls_are_bounded(self):
        for name in ("VAL_SQL", "SECTOR_SQL", "BENCH_SQL", "STOCK_SAMPLE_SQL", "FRESH_SQL"):
            self.assertIn("ts >=", getattr(accuracy_check, name), name)

    def test_per_stock_second_source_skips_without_api_key(self):
        import os
        orig = os.environ.pop("TIINGO_API_KEY", None)
        try:
            self.assertEqual(accuracy_check.per_stock_second_source(None), (0, []))
        finally:
            if orig is not None:
                os.environ["TIINGO_API_KEY"] = orig


class UniverseExpansionTest(unittest.TestCase):
    """ADR 0029: five universes, two markets."""

    def test_prediction_benchmarks_cover_all_universes(self):
        for u in ("SP500", "SP400", "SP600", "NIFTY500", "NIFTYMICROCAP250"):
            self.assertIn(u, predictions.BENCH)

    def test_valuation_market_mapping(self):
        import valuation
        self.assertEqual(valuation.market("SP400"), "US")
        self.assertEqual(valuation.market("NIFTYMICROCAP250"), "IN")
        for m in ("US", "IN"):
            self.assertIn(m, valuation.TENOR)
            self.assertIn(m, valuation.FALLBACK_10Y)


class NseUniverseDummyFilter(unittest.TestCase):
    """2026-11-12: NSE index files carry DUMMY placeholder rows after demergers."""

    def test_dummy_rows_skipped(self):
        import universe_refresh as ur
        csv_text = ("Company Name,Industry,Symbol,Series,ISIN Code\n"
                    "HEG Ltd.,Capital Goods,HEG,EQ,INE545A01024\n"
                    "Dummy HEG,Capital Goods,DUMMYHEG,EQ,DUMMY0000001\n"
                    "Infra Co,Construction,INXGN,BE,INE000000001\n")

        class Resp:
            text = csv_text
            headers = {"content-type": "text/csv"}

            def raise_for_status(self):
                pass

        real = ur.requests.get
        ur.requests.get = lambda *a, **k: Resp()
        try:
            rows = ur.nse_universe("NIFTY500", "http://x", None)
        finally:
            ur.requests.get = real
        self.assertEqual([r[1] for r in rows], ["HEG.NS"])


class PredictionRebase(unittest.TestCase):
    """2026-11-19: the return base is re-read on today's adjustment basis."""

    class Cur:
        def __init__(self, answers):
            self.answers, self.sql, self.last = answers, [], None

        def execute(self, sql, params=()):
            self.sql.append(" ".join(sql.split()))
            self.last = self.answers.get(params)

        def fetchone(self):
            return self.last

    def test_split_after_the_snapshot_is_not_booked_as_a_return(self):
        ts = datetime(2026, 9, 1, tzinfo=timezone.utc)
        # snapshot stored 200.0; a later 2:1 split restated that day's adj_close to 100.0
        cur = self.Cur({("AAPL", ts, ts): (100.0,)})
        base = predictions.rebased(cur, {}, "AAPL", ts, 200.0)
        self.assertEqual(base, 100.0)
        self.assertAlmostEqual(110.0 / base - 1.0, 0.10)      # not 110/200 - 1 = -45 %
        self.assertIn("ts >=", cur.sql[0])                    # rule 9

    def test_falls_back_to_the_stored_close_and_caches(self):
        ts = datetime(2026, 9, 1, tzinfo=timezone.utc)
        cur, cache = self.Cur({}), {}
        self.assertEqual(predictions.rebased(cur, cache, "GONE", ts, 55.0), 55.0)
        predictions.rebased(cur, cache, "GONE", ts, 55.0)
        self.assertEqual(len(cur.sql), 1)


class PredictionMissedDayBackfill(unittest.TestCase):
    """F11: snapshot() backfills missed days in the last 7 days as well as latest."""

    def test_snapshot_backfills_missed_day_alongside_latest(self):
        d1 = datetime(2026, 12, 23, tzinfo=timezone.utc)
        d2 = datetime(2026, 12, 24, tzinfo=timezone.utc)
        deleted, inserted = [], []

        class FakeCur:
            def __init__(self):
                self._res = []
                self._one = None

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def execute(self, sql, params=()):
                s = " ".join(sql.split())
                if s.startswith("SELECT max(ts)"):
                    self._one = (d2,)
                elif s.startswith("SELECT DISTINCT s.ts"):
                    self._res = [(d1,)] if params == ("screener_rank",) else []
                elif s.startswith("SELECT s.symbol"):
                    self._res = [("AAPL", "SP500", 1.0, 80.0, 200.0)]
                elif s.startswith("SELECT v.symbol"):
                    self._res = [("AAPL", "SP500", 15.0, 230.0, 200.0)]
                elif s.startswith("DELETE FROM prediction_snapshots"):
                    deleted.append(params)

            def executemany(self, sql, rows):
                inserted.extend(rows)

            def fetchone(self):
                return self._one

            def fetchall(self):
                return self._res

        class FakeConn:
            def cursor(self):
                return FakeCur()

            def transaction(self):
                class _Tx:
                    def __enter__(self):
                        return self

                    def __exit__(self, *a):
                        pass
                return _Tx()

        count = predictions.snapshot(FakeConn())
        # screener_rank for d1 (missed) + d2 (latest), valuation_upside for d2 (latest)
        self.assertEqual(count, 3)
        self.assertIn(("screener_rank", d1), deleted)
        self.assertIn(("screener_rank", d2), deleted)
        self.assertIn(("valuation_upside", d2), deleted)
        self.assertIn("ts >= s.ts - interval '10 days'", predictions.SNAP_SCORES_SQL)
        self.assertIn("ts >= v.ts - interval '10 days'", predictions.SNAP_VAL_SQL)


class SecMapOutage(unittest.TestCase):
    """2026-11-19: an SEC outage must not fail the S&P constituent refresh."""

    def test_map_failure_degrades_to_empty(self):
        import universe_refresh as ur

        def down(*a, **k):
            raise ConnectionError("sec.gov down")
        real, ur._sec_map = ur.requests.get, None
        ur.requests.get = down
        try:
            self.assertEqual(ur.sec_cik_map(), {})
            self.assertEqual(ur.sec_cik_map(), {})        # cached: one attempt per run
        finally:
            ur.requests.get, ur._sec_map = real, None

    def test_upsert_keeps_the_stored_cik_when_the_new_one_is_empty(self):
        import inspect
        import universe_refresh as ur
        self.assertIn("COALESCE(NULLIF(EXCLUDED.cik, ''), universe_constituents.cik)",
                      inspect.getsource(ur.main))


if __name__ == "__main__":
    unittest.main()
