"""Unit tests for the intrinsic-valuation engine (ADR 0026) — no network, no DB.

    python3 tests/test_valuation.py

mdjob is stubbed BEFORE import; value_one() and the aggregators are exercised
directly with crafted inputs. Proves each famous method's math and gating:
Graham, sector peer multiple (P/B swap for financials), FCF perpetuity,
two-stage DCF, Gordon DDM, Greenwald EPV (debt netted, no cash credit),
residual income (ROE gate + multiple cap), Lynch PEG — plus the median
composite, growth clamps, and the sector_metrics aggregation.
"""
import importlib.util
import sys
import types
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "manifests/stock-screener/scripts/valuation.py"

MDJOB = types.ModuleType("mdjob")
MDJOB.connect = lambda: None
MDJOB.job_run = lambda name: None
sys.modules["mdjob"] = MDJOB

spec = importlib.util.spec_from_file_location("valuation", SCRIPT)
va = importlib.util.module_from_spec(spec)
spec.loader.exec_module(va)

RATES = {"US": {"cost_of_equity": 0.095, "wacc_unlevered": 0.095,
               "terminal_growth": 0.025, "risk_free": 0.05, "erp": 0.045,
               "rate_observed": True, "rate_age_days": 0},
         "IN": {"cost_of_equity": 0.12, "wacc_unlevered": 0.12,
               "terminal_growth": 0.040, "risk_free": 0.065, "erp": 0.055,
               "rate_observed": True, "rate_age_days": 0}}
STYLES = {"Financials": "financial", "Information Technology": "tech_growth"}
WEIGHTS = {("financial", "pe"): 2, ("financial", "pb"): 3, ("financial", "fcf"): 0,
           ("tech_growth", "pe"): 2, ("tech_growth", "pb"): 2,
           ("tech_growth", "fcf"): 3,
           ("default", "pe"): 2, ("default", "pb"): 2, ("default", "fcf"): 2}
WEIGHTS[("financial", "pe")] = 1                  # P/E misleading -> P/B peer path


def yrs(metric_values, start=2020):
    return [(date(start + i, 12, 31), v) for i, v in enumerate(metric_values)]


def tech(close=100.0):
    """A profitable tech name: every method should have usable inputs."""
    d = {"universe": "SP500", "sector": "Information Technology", "close": close,
         "market_cap": 1000.0 * close,            # 1,000 implied shares
         "eps": 5.0, "shareholder_equity": 40000.0, "roe": 0.20,
         "total_debt": 10000.0, "pe": 20.0, "pb": 2.5}
    hist = {"total_revenue": yrs([100e3, 110e3, 121e3, 133.1e3, 146.41e3]),  # 10%
            "eps": yrs([3.0, 3.5, 4.0, 4.5, 5.0]),
            "dividends_paid": yrs([900.0, 950.0, 1000.0, 1050.0, 1100.0]),
            "ocf": yrs([9000.0, 10000.0, 11000.0, 12000.0, 13000.0]),
            "capex": yrs([2000.0, 2500.0, 3000.0, 3000.0, 3000.0]),
            "operating_income": yrs([8000.0, 9000.0, 10000.0, 11000.0, 12000.0])}
    return d, hist


MEDIANS = {("SP500", "Information Technology"): {"pe": 24.0, "pb": 5.0},
           ("SP500", "Financials"): {"pe": 11.0, "pb": 1.4}}


def run_one(d, hist):
    return va.value_one(d, hist, MEDIANS, STYLES, WEIGHTS, RATES)


class Methods(unittest.TestCase):
    def test_graham(self):
        out = run_one(*tech())
        self.assertAlmostEqual(out["graham"], (22.5 * 5.0 * 40.0) ** 0.5, places=6)

    def test_peer_multiple_uses_sector_pe_for_tech(self):
        out = run_one(*tech())
        self.assertAlmostEqual(out["peer_multiple"], 24.0 * 5.0, places=6)

    def test_financials_swap_to_pb_times_bvps_and_skip_fcf(self):
        d, hist = tech()
        d["sector"] = "Financials"
        out = run_one(d, hist)
        self.assertAlmostEqual(out["peer_multiple"], 1.4 * 40.0, places=6)  # P/B x BVPS
        self.assertIsNone(out["fcf_yield"])   # weight 0: bank FCF is meaningless
        self.assertIsNone(out["dcf"])         # DCF rides the same FCF gate

    def test_fcf_perpetuity(self):
        out = run_one(*tech())
        self.assertAlmostEqual(out["fcf_yield"], 10000.0 / 1000.0 / 0.095, places=6)

    def test_dcf_two_stage_matches_hand_rolled_sum(self):
        out = run_one(*tech())
        r, g, f, pv = 0.095, 0.10, 10000.0, 0.0
        for t in range(1, 6):
            f *= 1 + g
            pv += f / (1 + r) ** t
        pv += f * 1.025 / (r - 0.025) / (1 + r) ** 5
        self.assertAlmostEqual(out["dcf"], pv / 1000.0, places=6)
        self.assertAlmostEqual(out["growth_used"], 0.10, places=3)

    def test_growth_clamped_at_15_percent(self):
        d, hist = tech()
        hist["total_revenue"] = yrs([100.0, 150.0, 225.0, 337.5, 506.25])  # 50%/yr
        self.assertAlmostEqual(run_one(d, hist)["growth_used"], 0.15, places=6)

    def test_ddm_gordon_growth(self):
        out = run_one(*tech())
        gd = (1100.0 / 900.0) ** (1 / 4.0) - 1          # ~5.15%, under the 8% clamp
        dps = 1100.0 / 1000.0
        self.assertAlmostEqual(out["ddm"], dps * (1 + gd) / (0.095 - gd), places=4)

    def test_epv_nets_debt_and_floors_at_zero(self):
        out = run_one(*tech())
        # EPV now discounts at WACC: rf=0.05, kd=(0.05+0.02)*0.75=0.0525,
        # WACC = (100000*0.095 + 10000*0.0525)/110000 = 0.091136...
        rf, kd = 0.05, (0.05 + 0.02) * 0.75
        wacc = (100000.0 * 0.095 + 10000.0 * kd) / 110000.0
        expect = (10000.0 * 0.75 / wacc - 10000.0) / 1000.0
        self.assertAlmostEqual(out["epv"], expect, places=6)
        d, hist = tech()
        d["total_debt"] = 1e9                            # debt swamps the EPV
        self.assertIsNone(run_one(d, hist)["epv"])

    def test_residual_income_gate_and_cap(self):
        out = run_one(*tech())
        jpb = (0.20 - 0.025) / (0.095 - 0.025)
        self.assertAlmostEqual(out["residual_income"], jpb * 40.0, places=6)
        d, hist = tech()
        d["roe"] = 0.05                                  # below r but above g_T: valued below book
        jpb = (0.05 - 0.025) / (0.095 - 0.025)
        self.assertAlmostEqual(run_one(d, hist)["residual_income"], jpb * 40.0, places=6)
        d["roe"] = 3.0                                   # absurd ROE: multiple capped
        self.assertAlmostEqual(run_one(d, hist)["residual_income"],
                               va.JPB_CAP * 40.0, places=6)

    def test_peg_lynch(self):
        out = run_one(*tech())
        ge = (5.0 / 3.0) ** (1 / 4.0) - 1                # ~13.6% EPS CAGR
        self.assertAlmostEqual(out["peg_lynch"], 5.0 * ge * 100, places=4)

    def test_fair_value_is_median_and_upside_vs_close(self):
        out = run_one(*tech())
        vals = [out[c] for c in va.METHOD_COLS if out[c]]
        self.assertEqual(out["methods"], len(vals))
        import statistics
        self.assertAlmostEqual(out["fair_value"], statistics.median(vals), places=9)
        self.assertAlmostEqual(out["upside_pct"],
                               (out["fair_value"] / 100.0 - 1) * 100, places=9)

    def test_loss_maker_gets_no_earnings_methods_but_no_crash(self):
        d, hist = tech()
        d["eps"] = -2.0
        hist["eps"] = yrs([-1.0, -1.5, -2.0])
        out = run_one(d, hist)
        for m in ("graham", "peer_multiple", "peg_lynch"):
            self.assertIsNone(out[m])
        self.assertIsNotNone(out["fair_value"])  # cash/book methods still speak

    def test_no_close_returns_none(self):
        d, hist = tech()
        del d["close"]
        self.assertIsNone(run_one(d, hist))


class Sectors(unittest.TestCase):
    def test_sector_rows_aggregate_members_and_median_upside(self):
        data = {s: {"universe": "SP500", "sector": "S", "ret_6m": 0.10, "ret_12m": 0.2}
                for s in "ABCDE"}
        data["B"]["ret_6m"] = 0.30
        data["Z"] = {"universe": "SP500", "sector": "T"}
        today = datetime(2026, 10, 26)
        ups = {"A": 10.0, "B": 30.0, "C": 20.0, "D": 20.0, "E": 20.0}
        rows = va.sector_rows(data, {("SP500", "S"): {"pe": 15.0}}, ups, today)
        s = next(r for r in rows if r[1] == "S")
        self.assertEqual((s[3], s[4]), (5, 15.0))        # members, median_pe
        self.assertAlmostEqual(s[9], 0.14, places=9)     # avg ret_6m
        self.assertAlmostEqual(s[11], 20.0, places=9)    # median upside (n >= 5)
        t = next(r for r in rows if r[1] == "T")
        self.assertEqual(t[3], 1)
        self.assertIsNone(t[11])

    def test_median_needs_min_sample(self):
        # 2026-10-27: one thin SP400 name printed as a whole sector's view.
        data = {"A": {"universe": "SP400", "sector": "Materials"}}
        rows = va.sector_rows(data, {}, {"A": 209.0}, datetime(2026, 10, 27))
        self.assertIsNone(rows[0][11])
        thin = {"A": {"universe": "SP400", "sector": "Materials", "pe": 7.2}}
        self.assertEqual(va.sector_medians(thin), {("SP400", "Materials"): {}})


class NewMethodsADR0030(unittest.TestCase):
    def test_damodaran_fcff_hand_rolled(self):
        out = run_one(*tech())
        # Hand-roll: EBIT 12000, NOPAT 9000, capital 50000 -> ROC 0.18;
        # g = 10% revenue CAGR -> RR = 0.5556; rf = 0.05, kd = (0.07)(0.75);
        # E = 100000, D = 10000 -> WACC = (100000*0.095 + 10000*0.0525)/110000.
        nopat, roc, g = 12000.0 * 0.75, (12000.0 * 0.75) / 50000.0, 0.10
        rr = g / roc
        wacc = (100000.0 * 0.095 + 10000.0 * (0.05 + 0.02) * 0.75) / 110000.0
        pv, n = 0.0, nopat
        for t in range(1, 6):
            n *= 1 + g
            pv += n * (1 - rr) / (1 + wacc) ** t
        rr_t = 0.025 / roc
        pv += (n * 1.025 * (1 - rr_t) / (wacc - 0.025)) / (1 + wacc) ** 5
        self.assertAlmostEqual(out["damodaran_fcff"], (pv - 10000.0) / 1000.0,
                               places=6)

    def test_graham_growth_hand_rolled(self):
        out = run_one(*tech())
        # EPS CAGR 3->5 over 4y = 13.62%, clamp [0,15] keeps it; Y = 5% + 1%.
        g = (5.0 / 3.0) ** 0.25 - 1
        self.assertAlmostEqual(out["graham_growth"],
                               5.0 * (8.5 + 2 * g * 100) * 4.4 / 6.0, places=6)

    def test_damodaran_null_without_operating_income(self):
        d, hist = tech()
        hist.pop("operating_income")
        out = run_one(d, hist)
        self.assertIsNone(out["damodaran_fcff"])

    def test_methods_count_includes_new_columns(self):
        out = run_one(*tech())
        self.assertEqual(out["methods"], 10)


class ExtendedMethodsTest(unittest.TestCase):
    def test_ev_ebitda_peer_and_owner_earnings(self):
        d, hist = tech()
        d["ev_ebitda"] = 11.0
        medians = dict(MEDIANS)
        medians[("SP500", "Information Technology")] = {"pe": 24.0, "pb": 5.0, "ev_ebitda": 15.0}
        out = va.value_one(d, hist, medians, STYLES, WEIGHTS, RATES)
        # EV = 100000 + 10000 = 110000; implied EBITDA = 10000; target EV = 15 * 10000 = 150000;
        # eq = 140000 -> 140.0 per share
        self.assertAlmostEqual(out["ev_ebitda_peer"], 140.0, places=6)
        # Owner earnings: 5y FCFs are [7000, 7500, 8000, 9000, 10000] -> mean 8300;
        # (8300 * 1.025 / (0.095 - 0.025) - 10000) / 1000
        expect_oe = (8300.0 * 1.025 / (0.095 - 0.025) - 10000.0) / 1000.0
        self.assertAlmostEqual(out["owner_earnings"], expect_oe, places=6)

    def test_easton_mpeg_intangible_ri_and_total_payout_ddm(self):
        d, hist = tech()
        d["gross_profit"] = 32000.0
        hist["shares_outstanding"] = yrs([1050.0, 1030.0, 1000.0])  # ~2.91% buyback yield
        out = run_one(d, hist)
        ge = (5.0 / 3.0) ** 0.25 - 1
        dps0 = 1100.0 / 1000.0
        expect_mpeg = (5.0 * ge + 0.095 * dps0) / (0.095 ** 2)
        self.assertAlmostEqual(out["easton_mpeg"], expect_mpeg, places=6)
        self.assertIsNotNone(out["intangible_ri"])
        self.assertGreater(out["intangible_ri"], out["residual_income"])
        self.assertIsNotNone(out["total_payout_ddm"])
        self.assertGreater(out["total_payout_ddm"], out["ddm"])
        self.assertIsNotNone(out["practitioner_fair_value"])
        self.assertIsNotNone(out["academic_fair_value"])
        self.assertGreaterEqual(out["all_methods"], 13)

    def test_valuation_catalog_and_scientific_row(self):
        self.assertEqual(len(va.VALUATION_CATALOG), 34)
        keys = {row[0] for row in va.VALUATION_CATALOG}
        for col in va.PRACTITIONER_COLS + va.ACADEMIC_COLS:
            self.assertIn(col, keys)
        for row in va.VALUATION_CATALOG:
            self.assertIn(row[3], ("Practitioner", "Research-Backed"))
            self.assertTrue(row[4] and row[5] and row[6])
        d, hist = tech()
        d["scores"] = (73.5, 0.65, 0.85, 0.78, 0.65, 0.70)
        d["ret_12m"] = 0.25
        hist["total_assets"] = yrs([85000.0, 92000.0, 100000.0])
        hist["gross_profit"] = yrs([28000.0, 31000.0, 35000.0])
        hist["net_income"] = yrs([8000.0, 9500.0, 11000.0])
        hist["total_debt"] = yrs([12000.0, 11000.0, 10000.0])
        hist["current_assets"] = yrs([30000.0, 35000.0, 40000.0])
        hist["current_liabilities"] = yrs([15000.0, 15000.0, 15000.0])
        hist["shares_outstanding"] = yrs([1020.0, 1010.0, 1000.0])
        srow = va.scientific_row("TECH", datetime(2026, 11, 8), d, hist, size_pct=0.25)
        self.assertEqual(srow[0], "TECH")
        self.assertAlmostEqual(srow[4], 0.35, places=4)       # GP/A = 35000 / 100000
        self.assertAlmostEqual(srow[5], -0.02, places=4)      # Accruals = (11000 - 13000) / 100000
        self.assertEqual(srow[8], 9)                          # Piotroski F-score 9/9
        self.assertEqual(srow[11], "safe")                    # Altman Z'' zone
        self.assertEqual(srow[12], "Quality Compounder")      # Practitioner archetype
        self.assertEqual(srow[13], "QMJ + BAB Compounder (Asness 2019 / Frazzini 2014)")  # Academic archetype
        self.assertAlmostEqual(srow[14], 73.5, places=2)      # Practitioner composite
        self.assertAlmostEqual(srow[15], 72.6, places=2)      # Academic 1/N composite
        self.assertIsNotNone(srow[17])                        # Academic SQM multibagger score


class ReconciliationTest(unittest.TestCase):
    """Cross-method reconciliation: median + outlier flagging (>30% deviation)."""

    def test_flags_method_50_percent_above_median(self):
        # median of [100,100,100,150,100] = 100; epv = 150 is +50% → outlier
        vals = {"graham": 100.0, "dcf": 100.0, "ddm": 100.0,
                "epv": 150.0, "peg_lynch": 100.0}
        out = va.reconcile_methods(vals)
        self.assertTrue(out["epv"]["outlier"])
        self.assertAlmostEqual(out["epv"]["deviation_pct"], 0.50, places=4)
        for k, v in out.items():
            if k != "epv":
                self.assertFalse(v["outlier"], f"{k} should not be an outlier")

    def test_flags_method_40_percent_below_median(self):
        # median = 100; graham = 60 is -40% → outlier (>30% either direction)
        vals = {"graham": 60.0, "dcf": 100.0, "ddm": 100.0,
                "epv": 100.0, "peg_lynch": 100.0}
        out = va.reconcile_methods(vals)
        self.assertTrue(out["graham"]["outlier"])
        self.assertAlmostEqual(out["graham"]["deviation_pct"], 0.40, places=4)

    def test_below_threshold_not_flagged(self):
        # max deviation is 10% (< 30%) → nothing flagged
        vals = {"graham": 90.0, "dcf": 100.0, "ddm": 110.0,
                "epv": 100.0, "peg_lynch": 95.0}
        out = va.reconcile_methods(vals)
        self.assertFalse(any(v["outlier"] for v in out.values()))

    def test_none_values_not_flagged(self):
        vals = {"graham": None, "dcf": 100.0, "ddm": 100.0,
                "epv": 100.0, "peg_lynch": 100.0}
        out = va.reconcile_methods(vals)
        self.assertIsNone(out["graham"]["value"])
        self.assertFalse(out["graham"]["outlier"])
        self.assertEqual(out["graham"]["deviation_pct"], 0.0)

    def test_fewer_than_three_values_no_flags(self):
        # With < 3 methods nothing is flagged even if they disagree wildly.
        vals = {"graham": 100.0, "dcf": 500.0}
        out = va.reconcile_methods(vals)
        self.assertFalse(any(v["outlier"] for v in out.values()))

    def test_custom_threshold(self):
        vals = {"graham": 100.0, "dcf": 100.0, "ddm": 100.0,
                "epv": 125.0, "peg_lynch": 100.0}
        # deviation = 25%: flagged at 20% threshold, not at 30%
        self.assertTrue(va.reconcile_methods(vals, threshold=0.20)["epv"]["outlier"])
        self.assertFalse(va.reconcile_methods(vals, threshold=0.30)["epv"]["outlier"])


class LBOTest(unittest.TestCase):
    """Leveraged Buyout valuation: known inputs → expected per-share value."""

    def test_basic_lbo_per_share(self):
        # ebitda=100, fcf=20, net_debt=400, shares_out=100
        # Entry EV = 800, Entry Debt = 480, Cum FCF = 100
        # Exit EV = 800, Exit Net Debt = 380, Equity = 420
        # PV = 420 / 1.2^5 = 168.787..., Per share = 1.6879
        financials = {"ebitda": 100.0, "fcf": 20.0, "net_debt": 400.0, "shares_out": 100.0}
        result = va.lbo_valuation(financials)
        expected = 420.0 / ((1.20 ** 5) * 100.0)
        self.assertAlmostEqual(result, expected, places=6)

    def test_lbo_uses_custom_assumptions(self):
        financials = {"ebitda": 100.0, "fcf": 20.0, "net_debt": 400.0, "shares_out": 100.0}
        assumptions = {"entry_multiple": 6.0, "exit_multiple": 6.0,
                       "debt_pct": 0.50, "hold_years": 3, "hurdle_rate": 0.10}
        # Entry EV = 600, Entry Debt = 300, Cum FCF = 60
        # Exit EV = 600, Exit Net Debt = 240, Equity = 360
        # PV = 360 / 1.1^3 = 270.522..., Per share = 2.7052
        result = va.lbo_valuation(financials, assumptions)
        expected = 360.0 / ((1.10 ** 3) * 100.0)
        self.assertAlmostEqual(result, expected, places=6)

    def test_none_when_missing_ebitda(self):
        self.assertIsNone(va.lbo_valuation({"fcf": 20.0, "net_debt": 400.0, "shares_out": 100.0}))

    def test_none_when_missing_fcf(self):
        self.assertIsNone(va.lbo_valuation({"ebitda": 100.0, "net_debt": 400.0, "shares_out": 100.0}))

    def test_none_when_missing_net_debt(self):
        self.assertIsNone(va.lbo_valuation({"ebitda": 100.0, "fcf": 20.0, "shares_out": 100.0}))

    def test_none_when_missing_shares_out(self):
        self.assertIsNone(va.lbo_valuation({"ebitda": 100.0, "fcf": 20.0, "net_debt": 400.0}))

    def test_none_when_invalid_inputs(self):
        self.assertIsNone(va.lbo_valuation({"ebitda": 0.0, "fcf": 20.0, "net_debt": 400.0, "shares_out": 100.0}))
        self.assertIsNone(va.lbo_valuation({"ebitda": 100.0, "fcf": -5.0, "net_debt": 400.0, "shares_out": 100.0}))
        self.assertIsNone(va.lbo_valuation({"ebitda": 100.0, "fcf": 20.0, "net_debt": 400.0, "shares_out": 0.0}))

    def test_none_when_equity_value_nonpositive(self):
        # fcf <= 0 → None
        self.assertIsNone(va.lbo_valuation({"ebitda": 10.0, "fcf": 0.0,
                                            "net_debt": 100.0, "shares_out": 100.0}))
        # Entry debt (100) > exit EV (80) and small FCF paydown → negative equity → None
        self.assertIsNone(va.lbo_valuation(
            {"ebitda": 10.0, "fcf": 1.0, "net_debt": 100.0, "shares_out": 100.0},
            assumptions={"entry_multiple": 10.0, "exit_multiple": 8.0,
                         "debt_pct": 1.0, "hold_years": 5}))


class MonteCarloTest(unittest.TestCase):
    """monte_carlo_valuation: reproducible percentile distribution wrapper."""

    def base_x(self, **params):
        return params.get("x")

    def test_reproducible_with_seed(self):
        dists = {"x": ("normal", (100.0, 10.0))}
        r1 = va.monte_carlo_valuation(self.base_x, dists, n_sims=2000, seed=7)
        r2 = va.monte_carlo_valuation(self.base_x, dists, n_sims=2000, seed=7)
        self.assertEqual(r1, r2)
        self.assertEqual(len(r1["samples"]), 100)  # capped at 100

    def test_p50_close_to_mean_for_normal(self):
        dists = {"x": ("normal", (100.0, 5.0))}
        r = va.monte_carlo_valuation(self.base_x, dists, n_sims=5000, seed=3)
        self.assertAlmostEqual(r["p50"], 100.0, delta=2.0)
        self.assertAlmostEqual(r["mean"], 100.0, delta=2.0)
        self.assertGreater(r["std"], 0)
        self.assertLess(r["p10"], r["p50"])
        self.assertLess(r["p50"], r["p90"])

    def test_lognormal_all_positive(self):
        dists = {"x": ("lognormal", (4.0, 0.5))}
        r = va.monte_carlo_valuation(self.base_x, dists, n_sims=1000, seed=1)
        self.assertTrue(all(s > 0 for s in r["samples"]))
        self.assertGreater(r["p10"], 0)

    def test_uniform_within_bounds(self):
        dists = {"x": ("uniform", (10.0, 20.0))}
        r = va.monte_carlo_valuation(self.base_x, dists, n_sims=1000, seed=2)
        self.assertTrue(all(10.0 <= s <= 20.0 for s in r["samples"]))
        self.assertAlmostEqual(r["mean"], 15.0, delta=0.5)

    def test_triangular_within_bounds(self):
        dists = {"x": ("triangular", (0.0, 100.0, 50.0))}
        r = va.monte_carlo_valuation(self.base_x, dists, n_sims=1000, seed=2)
        self.assertTrue(all(0.0 <= s <= 100.0 for s in r["samples"]))

    def test_unknown_dist_raises(self):
        dists = {"x": ("beta", (1.0, 1.0))}
        with self.assertRaises(ValueError):
            va.monte_carlo_valuation(self.base_x, dists, n_sims=10, seed=1)

    def test_none_when_all_none(self):
        def always_none(**params):
            return None
        dists = {"x": ("normal", (100.0, 10.0))}
        self.assertIsNone(va.monte_carlo_valuation(always_none, dists, n_sims=50, seed=1))


class PeerScreenTest(unittest.TestCase):
    """peer_screen: sector/size peer selection + median vs target."""

    def _make_query(self, sector="Technology", target_mcap=1000.0,
                    peers=None, metrics_map=None):
        """Mock query_fn. peers: list of (symbol, mcap). metrics_map: {symbol: {metric: val}}."""
        peers = peers or []
        metrics_map = metrics_map or {}

        def query_fn(sql, args=()):
            sql_l = sql.lower()
            if "universe_constituents" in sql_l:
                if "metric='market_cap'" not in sql_l:
                    # sector lookup (symbol=%s) OR peer candidates
                    if args and args[0] == "TGT" and "symbol<>" not in sql_l:
                        return [(sector,)] if sector else []
                    return [(p[0],) for p in peers]
                return []
            if "stock_fundamentals" in sql_l:
                if "metric in (" in sql_l:
                    # latest metrics per symbol (target + peers)
                    out = []
                    for sym in ["TGT"] + [p[0] for p in peers]:
                        for metric, val in metrics_map.get(sym, {}).items():
                            out.append((sym, metric, val))
                    return out
                if "market_cap" in sql_l:
                    if "distinct on (symbol)" in sql_l:
                        # peer caps
                        return [(p[0], p[1]) for p in peers
                                if 0.5 * target_mcap <= p[1] <= 2.0 * target_mcap]
                    # target mcap (latest, LIMIT 1)
                    return [(target_mcap,)] if target_mcap is not None else []
                return []
            return []
        return query_fn

    def test_peer_selection_within_mcap_range(self):
        peers = [("A", 900.0), ("B", 1100.0), ("C", 300.0), ("D", 2500.0)]
        qfn = self._make_query(peers=peers, target_mcap=1000.0,
                               metrics_map={"TGT": {"pe": 20.0},
                                            "A": {"pe": 18.0},
                                            "B": {"pe": 22.0}})
        res = va.peer_screen("TGT", qfn)
        self.assertIsNotNone(res)
        self.assertEqual(res["peer_count"], 2)  # C (300<500) and D (2500>2000) excluded
        self.assertEqual({p["symbol"] for p in res["peers"]}, {"A", "B"})

    def test_peer_median_and_vs_peer_pct(self):
        peers = [("A", 900.0), ("B", 1100.0), ("C", 1000.0)]
        qfn = self._make_query(peers=peers, target_mcap=1000.0,
                               metrics_map={"TGT": {"pe": 30.0},
                                            "A": {"pe": 20.0},
                                            "B": {"pe": 20.0},
                                            "C": {"pe": 40.0}})
        res = va.peer_screen("TGT", qfn)
        self.assertIsNotNone(res)
        # median of [20, 20, 40] = 20; target 30 → +50%
        self.assertAlmostEqual(res["peer_median"]["pe"], 20.0)
        self.assertAlmostEqual(res["target_vs_peer_pct"]["pe"], 50.0, places=4)
        self.assertEqual(res["target"]["sector"], "Technology")
        self.assertEqual(res["target"]["market_cap"], 1000.0)

    def test_none_when_no_sector(self):
        qfn = self._make_query(sector=None, target_mcap=1000.0)
        self.assertIsNone(va.peer_screen("TGT", qfn))

    def test_none_when_no_market_cap(self):
        qfn = self._make_query(sector="Technology", target_mcap=None)
        self.assertIsNone(va.peer_screen("TGT", qfn))

    def test_none_when_no_peers_in_range(self):
        peers = [("A", 300.0), ("B", 2500.0)]  # both outside 0.5x–2.0x of 1000
        qfn = self._make_query(peers=peers, target_mcap=1000.0)
        self.assertIsNone(va.peer_screen("TGT", qfn))

    def test_peers_capped_and_sorted_by_proximity(self):
        peers = [("A", 501.0), ("B", 999.0), ("C", 1001.0), ("D", 1999.0)]
        qfn = self._make_query(peers=peers, target_mcap=1000.0,
                               metrics_map={s: {"pe": 20.0}
                                            for s in ["TGT", "A", "B", "C", "D"]})
        res = va.peer_screen("TGT", qfn, max_peers=2)
        self.assertEqual(res["peer_count"], 2)


class ResidualIncomeTest(unittest.TestCase):
    """Damodaran-style residual income valuation: known inputs → expected output."""

    def test_ri_per_share_with_fade_and_terminal(self):
        # bv=50, roe=20%, ke=10%, fade linearly to industry median 15% over 5y,
        # terminal_growth=3%, persistence=40%.
        # Hand-rolled: PV of RI ≈ 13.6276, terminal ≈ 8.8703, value ≈ 72.4979
        financials = {"book_value_per_share": 50.0, "roe": 0.20,
                      "cost_of_equity": 0.10}
        assumptions = {"industry_median_roe": 0.15}
        result = va.residual_income_valuation(financials, assumptions)
        expected = 72.4979
        self.assertAlmostEqual(result, expected, places=3)

    def test_ri_fades_to_ke_when_no_industry_median(self):
        # fade_target defaults to ke → RI fades to 0 → terminal = 0,
        # PV of RI over flat roe=ke is 0 → value = book value = 50
        financials = {"book_value_per_share": 50.0, "roe": 0.20, "cost_of_equity": 0.10}
        result = va.residual_income_valuation(financials)
        # roe fades 0.20 -> 0.10 over 5y, so RI > 0 during forecast, value > bv
        self.assertGreater(result, 50.0)

    def test_none_when_missing_book_value(self):
        self.assertIsNone(va.residual_income_valuation({"roe": 0.20, "cost_of_equity": 0.10}))

    def test_none_when_missing_roe(self):
        self.assertIsNone(va.residual_income_valuation({"book_value_per_share": 50.0,
                                                        "cost_of_equity": 0.10}))

    def test_none_when_missing_ke(self):
        self.assertIsNone(va.residual_income_valuation({"book_value_per_share": 50.0,
                                                        "roe": 0.20}))

    def test_none_when_invalid_inputs(self):
        self.assertIsNone(va.residual_income_valuation({"book_value_per_share": 0.0,
                                                        "roe": 0.20, "cost_of_equity": 0.10}))
        self.assertIsNone(va.residual_income_valuation({"book_value_per_share": 50.0,
                                                        "roe": 0.20, "cost_of_equity": 0.0}))


if __name__ == "__main__":
    unittest.main()
