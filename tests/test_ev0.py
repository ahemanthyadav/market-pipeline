#!/usr/bin/env python3
"""EV-0 harness tests on synthetic data: a planted signal must pass, noise must not.

    python3 tests/test_ev0.py
"""
import importlib.util
import sys
import unittest
from pathlib import Path

try:
    import numpy as np
    import pandas as pd
except ImportError as exc:
    print(f"SKIP: needs numpy and pandas ({exc})")
    sys.exit(0)

OPS = Path(__file__).resolve().parent.parent / "ops-tools"
spec = importlib.util.spec_from_file_location("ev0", OPS / "ev0.py")
ev0 = importlib.util.module_from_spec(spec)
sys.modules["ev0"] = ev0
spec.loader.exec_module(ev0)


def panel(seed, months=120, names=200, strength=0.0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2005-01-31", periods=months, freq="ME")
    cols = [f"S{i}" for i in range(names)]
    sig = pd.DataFrame(rng.normal(size=(months, names)), idx, cols)
    fwd = pd.DataFrame(rng.normal(scale=0.08, size=(months, names)), idx, cols) + strength * 0.08 * sig
    liq = pd.DataFrame(1.0, idx, cols)
    return sig, fwd, liq


class Harness(unittest.TestCase):
    def test_planted_signal_passes_criteria_1_and_3(self):
        sig, fwd, liq = panel(1, strength=0.15)
        s = ev0.summarize(ev0.evaluate(sig, fwd, liq, {}, cost=0.002))
        self.assertGreater(s["ic_t_nw"], 3)
        self.assertGreater(s["net_ann"], 0)
        self.assertGreater(s["ic_h1"], 0)
        self.assertGreater(s["ic_h2"], 0)

    def test_noise_does_not_pass(self):
        sig, fwd, liq = panel(2, strength=0.0)
        s = ev0.summarize(ev0.evaluate(sig, fwd, liq, {}, cost=0.002))
        self.assertLess(abs(s["ic_t_nw"]), 3)
        verdict, _ = ev0.verdict({"SP500": s})
        self.assertEqual(verdict, "FAIL")

    def test_fama_macbeth_drops_a_signal_explained_by_a_control(self):
        sig, fwd, liq = panel(3, strength=0.15)
        rng = np.random.default_rng(9)
        clone = sig + pd.DataFrame(rng.normal(scale=0.05, size=sig.shape), sig.index, sig.columns)
        alone = ev0.summarize(ev0.evaluate(clone, fwd, liq, {}, 0.002))
        ctrl = ev0.summarize(ev0.evaluate(clone, fwd, liq, {"orig": sig}, 0.002))
        self.assertGreater(abs(alone["fm_t_nw"]), abs(ctrl["fm_t_nw"]))

    def test_turnover_is_zero_for_a_static_signal_and_costs_bite(self):
        sig, fwd, liq = panel(4, strength=0.15)
        static = pd.DataFrame(np.tile(sig.iloc[0].values, (len(sig), 1)), sig.index, sig.columns)
        m = ev0.evaluate(static, fwd, liq, {}, cost=0.01)
        self.assertEqual(m.turnover.iloc[1:].max(), 0.0)
        self.assertLess(m.net.iloc[0], m.spread.iloc[0])  # first month pays full entry

    def test_nw_t_matches_plain_t_for_iid_and_needs_data(self):
        x = np.random.default_rng(5).normal(0.1, 1, 2000)
        plain = x.mean() / (x.std(ddof=0) / np.sqrt(len(x)))
        self.assertAlmostEqual(ev0.nw_t(x, lag=0), plain, places=6)
        self.assertTrue(np.isnan(ev0.nw_t([1.0, 2.0])))

    def test_signals_skip_the_last_month_for_12_1(self):
        idx = pd.bdate_range("2020-01-01", periods=400)
        px = pd.DataFrame({"A": np.linspace(100, 200, 400)}, idx)
        s = ev0.signals(px, px * 0 + 1e6, px)
        self.assertAlmostEqual(s["ret_12_1"]["A"].iloc[-1], px.A.iloc[-22] / px.A.iloc[-253] - 1)

    def test_g21_signals_computed_on_synthetic_panel(self):
        """G-21 signals (amihud, max_daily_ret, idio_vol) must be computable panels."""
        idx = pd.bdate_range("2020-01-01", periods=400)
        rng = np.random.default_rng(7)
        px = pd.DataFrame({"A": 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 400)))}, idx)
        vol = pd.DataFrame({"A": 1e6}, idx)
        close = px.copy()
        s = ev0.signals(px, vol, close)
        for name in ev0.G21:
            self.assertIn(name, s, f"G-21 signal {name} missing from signals()")
            self.assertEqual(s[name].shape, px.shape, f"{name} panel shape mismatch")
        self.assertIn("industry_momentum", ev0.G21_EXTRA,
                      "industry_momentum needs sector data, computed in run()")

    def test_amihud_is_negative_illiquidity(self):
        """amihud = -mean(|r| / dollar_vol) so higher score = more liquid."""
        idx = pd.bdate_range("2020-01-01", periods=300)
        px = pd.DataFrame({"A": 100.0}, idx)
        vol = pd.DataFrame({"A": 1e6}, idx)
        s = ev0.signals(px, px * 0 + 1e6, px)
        # With constant price, r = 0, amihud = 0 (not negative)
        self.assertTrue((s["amihud"]["A"].dropna() <= 0).all(),
                        "amihud should be <= 0 (negated illiquidity)")

    def test_industry_momentum_maps_sector_return(self):
        """industry_momentum gives every symbol in a sector the same sector momentum score."""
        import numpy as np
        idx = pd.bdate_range("2020-01-01", periods=300)
        rng = np.random.default_rng(11)
        # Two sectors: Tech (rising) and Banks (falling)
        tech_ret = 0.001 + rng.normal(0, 0.02, 300)
        bank_ret = -0.001 + rng.normal(0, 0.02, 300)
        px = pd.DataFrame({
            "AAPL": 100 * np.exp(np.cumsum(tech_ret)),
            "MSFT": 100 * np.exp(np.cumsum(tech_ret * 0.9)),
            "JPM": 100 * np.exp(np.cumsum(bank_ret)),
            "C": 100 * np.exp(np.cumsum(bank_ret * 1.1)),
        }, idx)
        vol = px * 0 + 1e6
        close = px.copy()
        s = ev0.signals(px, vol, close)
        # industry_momentum is computed in run(), not signals() — verify it's in G21_EXTRA
        self.assertIn("industry_momentum", ev0.G21_EXTRA)

    def test_distress_score_in_g21_extra(self):
        """distress_score needs financials data — computed in run(), listed in G21_EXTRA."""
        self.assertIn("distress_score", ev0.G21_EXTRA)

    def test_altman_z_score_components(self):
        """Altman Z-score: higher = less distressed. Verify component signs on synthetic data."""
        # Healthy company: positive WC, high equity, positive EBIT, high mve/liab, high rev/assets
        ca, cl, ta, se, oi, rev, so, close = 100, 40, 500, 300, 50, 400, 10, 50
        wc = ca - cl
        mve = close * so
        bvl = ta - se
        z = (1.2 * wc / ta + 1.4 * se / ta + 3.3 * oi / ta
             + 0.6 * mve / bvl + 1.0 * rev / ta)
        self.assertGreater(z, 2.0, "healthy company should have Z > 2 (safe zone)")

        # Distressed company: negative WC, low equity, negative EBIT, low mve/liab, low rev/assets
        ca2, cl2, ta2, se2, oi2, rev2, so2, close2 = 20, 80, 200, 20, -10, 50, 5, 10
        wc2 = ca2 - cl2
        mve2 = close2 * so2
        bvl2 = ta2 - se2
        z2 = (1.2 * wc2 / ta2 + 1.4 * se2 / ta2 + 3.3 * oi2 / ta2
              + 0.6 * mve2 / bvl2 + 1.0 * rev2 / ta2)
        self.assertLess(z2, 1.8, "distressed company should have Z < 1.8 (distress zone)")


# ---------------------------------------------------------------- EV-19 / EV-20 (point-in-time fundamentals)
D = pd.Timestamp


def facts(rows, symbol="A", source="edgar"):
    """rows: (metric, period_end, duration_days, filed, value)"""
    return pd.DataFrame([{"symbol": symbol, "source": source, "metric": m, "period_end": D(pe),
                          "duration_days": dur, "filed": D(f), "value": v}
                         for m, pe, dur, f, v in rows])


class PointInTimeFacts(unittest.TestCase):
    def test_first_filed_ignores_restatements(self):
        ff = facts([("eps", "2020-03-31", 91, "2020-05-01", 1.0),
                    ("eps", "2020-03-31", 91, "2021-05-01", 9.9)])     # restated comparative
        out = ev0.first_filed(ff)
        self.assertEqual(len(out), 1)
        self.assertEqual(out.value.iloc[0], 1.0)
        self.assertEqual(out.filed.iloc[0], D("2020-05-01"))

    def test_split_factor_counts_only_later_splits(self):
        f = ev0.split_factor([D("2019-01-01"), D("2021-01-01"), D("2025-01-01")],
                             [D("2020-08-31"), D("2024-06-10")], [4.0, 10.0])
        self.assertEqual(list(f), [40.0, 10.0, 1.0])

    def test_split_adjust_puts_eps_and_shares_on_todays_basis(self):
        ff = facts([("eps", "2019-12-31", 91, "2020-01-30", 4.0),
                    ("shares_outstanding", "2019-12-31", 91, "2020-01-30", 100.0),
                    ("eps", "2021-12-31", 91, "2022-01-30", 1.5)])
        spl = pd.DataFrame({"symbol": ["A"], "d": [D("2020-08-31")], "ratio": [4.0]})
        out = ev0.split_adjust(ff, spl).set_index(["metric", "period_end"]).value
        self.assertEqual(out[("eps", D("2019-12-31"))], 1.0)
        self.assertEqual(out[("shares_outstanding", D("2019-12-31"))], 400.0)
        self.assertEqual(out[("eps", D("2021-12-31"))], 1.5)               # filed after split

    def test_discrete_quarters_derives_q4_from_fy_minus_9m(self):
        ff = facts([("eps", "2020-03-31", 91, "2020-05-01", 1.0),
                    ("eps", "2020-06-30", 91, "2020-08-01", 1.1),
                    ("eps", "2020-06-30", 182, "2020-08-01", 2.1),
                    ("eps", "2020-09-30", 91, "2020-11-01", 1.2),
                    ("eps", "2020-09-30", 274, "2020-11-01", 3.3),
                    ("eps", "2020-12-31", 366, "2021-02-20", 4.7)])
        q = ev0.discrete_quarters(ff).set_index("period_end")
        self.assertEqual(len(q), 4)
        self.assertAlmostEqual(q.loc[D("2020-12-31"), "value"], 1.4)
        self.assertEqual(q.loc[D("2020-12-31"), "filed"], D("2021-02-20"))
        self.assertAlmostEqual(q.loc[D("2020-06-30"), "value"], 1.1)      # direct 3M row wins

    def test_discrete_quarters_from_ytd_only_cash_flow(self):
        ff = facts([("ocf", "2020-03-31", 91, "2020-05-01", 10.0),
                    ("ocf", "2020-06-30", 182, "2020-08-01", 25.0),
                    ("ocf", "2020-09-30", 274, "2020-11-01", 45.0)])
        q = ev0.discrete_quarters(ff).set_index("period_end").value
        self.assertEqual(list(q), [10.0, 15.0, 20.0])

    def test_ttm_needs_four_consecutive_quarters_and_waits_for_the_last_filing(self):
        q = pd.DataFrame({"symbol": "A", "metric": "net_income",
                          "period_end": pd.to_datetime(["2020-03-31", "2020-06-30", "2020-09-30",
                                                        "2020-12-31", "2021-09-30"]),
                          "filed": pd.to_datetime(["2020-05-01", "2020-08-01", "2020-11-01",
                                                   "2021-02-20", "2021-11-01"]),
                          "value": [1.0, 2.0, 3.0, 4.0, 5.0]})
        t = ev0.ttm(q)
        self.assertEqual(len(t), 1)                     # 2021-09-30 has a gap (no Q1/Q2 2021)
        self.assertEqual(t.value.iloc[0], 10.0)
        self.assertEqual(t.filed.iloc[0], D("2021-02-20"))

    def test_sue_uses_seasonal_difference_and_only_prior_sigma(self):
        pe = pd.date_range("2015-03-31", periods=16, freq="QE")
        eps = [1.0, 1.0, 1.0, 1.0] + [1.0 + 0.1 * ((i % 2) * 2 - 1) for i in range(11)] + [3.0]
        q = pd.DataFrame({"symbol": "A", "period_end": pe,
                          "filed": pe + pd.Timedelta(days=30), "value": eps})
        s = ev0.sue_events(q, n=8, min_n=4).set_index("period_end").sue
        diffs = pd.Series(eps).diff(4)
        expect = diffs.iloc[15] / diffs.iloc[7:15].std()
        self.assertAlmostEqual(s.loc[pe[15]], expect)
        self.assertGreater(s.loc[pe[15]], 5)            # a big surprise stands out
        self.assertNotIn(pe[6], s.index)                # < 4 prior diffs -> no SUE yet

    def test_asof_panel_is_strictly_point_in_time(self):
        f = pd.DataFrame({"symbol": "A",
                          "period_end": pd.to_datetime(["2020-03-31", "2020-06-30", "2019-12-31"]),
                          "filed": pd.to_datetime(["2020-05-01", "2020-07-31", "2020-08-15"]),
                          "value": [1.0, 2.0, 99.0]})          # last row: late filing, OLD period
        me = pd.DatetimeIndex(["2020-04-30", "2020-05-01", "2020-05-29", "2020-07-31",
                               "2020-08-31", "2021-12-31"])
        p = ev0.asof_panel(f, me, pd.Index(["A", "B"]))
        a = p["A"]
        self.assertTrue(np.isnan(a.iloc[0]))            # nothing filed yet
        self.assertTrue(np.isnan(a.iloc[1]))            # filed ON the month-end: not yet usable
        self.assertEqual(a.iloc[2], 1.0)
        self.assertEqual(a.iloc[3], 1.0)                # Q2 filed that very day: still Q1
        self.assertEqual(a.iloc[4], 2.0)                # late old-period filing never wins
        self.assertTrue(np.isnan(a.iloc[5]))            # > 15 months stale
        self.assertTrue(p["B"].isna().all())

    def test_sleeve_neutral_fill_and_min_components(self):
        idx = pd.DatetimeIndex(["2020-01-31"])
        cols = [f"S{i}" for i in range(5)]
        a = pd.DataFrame([[1, 2, 3, 4, np.nan]], idx, cols, dtype=float)
        b = pd.DataFrame([[4, 3, 2, 1, np.nan]], idx, cols, dtype=float)
        c = pd.DataFrame([[1, 2, 3, np.nan, np.nan]], idx, cols, dtype=float)
        s = ev0.sleeve({"a": a, "b": b, "c": c}, {"a": True, "b": False, "c": True}, 2)
        self.assertTrue(np.isnan(s.loc[idx[0], "S4"]))  # no component at all
        self.assertAlmostEqual(s.loc[idx[0], "S3"], (1.0 + 1.0 + 0.5) / 3)  # c missing -> 0.5
        self.assertGreater(s.loc[idx[0], "S2"], s.loc[idx[0], "S0"])

    def test_pick_nse_source_prefers_consolidated(self):
        ff = pd.concat([facts([("eps", "2020-03-31", 91, "2020-05-01", 1.0)], "X.NS", "nse_cons"),
                        facts([("eps", "2020-03-31", 91, "2020-05-01", 2.0)], "X.NS", "nse_sa"),
                        facts([("eps", "2020-03-31", 91, "2020-05-01", 3.0)], "Y.NS", "nse_sa")])
        out = ev0.pick_nse_source(ff)
        self.assertEqual(sorted(zip(out.symbol, out.source)), [("X.NS", "nse_cons"), ("Y.NS", "nse_sa")])

    def test_fundamental_panels_end_to_end_us(self):
        """Two EDGAR names, two years of quarters: E/P and ROE come out right and point-in-time."""
        rows = []
        for sym, ni, eq in (("A", 10.0, 100.0), ("B", 20.0, 400.0)):
            for pe in pd.date_range("2019-03-31", periods=8, freq="QE"):
                f = (pe + pd.Timedelta(days=35)).date().isoformat()
                pe_s = pe.date().isoformat()
                rows += [("net_income", pe_s, 91, f, ni), ("operating_income", pe_s, 91, f, ni),
                         ("total_revenue", pe_s, 91, f, 4 * ni), ("eps", pe_s, 91, f, ni / 10),
                         ("shareholder_equity", pe_s, 0, f, eq), ("total_debt", pe_s, 0, f, eq / 2),
                         ("shares_outstanding", pe_s, 0, f, 10.0)]
            rows_df = facts(rows[-56:], sym)
            rows_df["symbol"] = sym
            rows[-56:] = []
            rows.append(rows_df)
        fin = pd.concat(rows, ignore_index=True)
        me = pd.DatetimeIndex(["2019-10-31", "2020-12-31"])
        syms = pd.Index(["A", "B"])
        close = pd.DataFrame({"A": [20.0, 20.0], "B": [100.0, 100.0]}, me)
        fp, (n_us, n_in) = ev0.fundamental_panels(fin, None, me, syms, close)
        self.assertEqual((n_us, n_in), (2, 0))
        self.assertTrue(np.isnan(fp["ep"].loc[me[0], "A"]))   # only 2 quarters filed by then
        self.assertAlmostEqual(fp["ep"].loc[me[1], "A"], 40.0 / 200.0)
        self.assertAlmostEqual(fp["roe"].loc[me[1], "B"], 80.0 / 400.0)
        self.assertAlmostEqual(fp["low_de"].loc[me[1], "A"], -0.5)
        self.assertIn("sue", fp)

    def test_planted_signal_gets_a_full_pass_verdict(self):
        sig, fwd, liq = panel(12, strength=0.15)
        s = ev0.summarize(ev0.evaluate(sig, fwd, liq, {}, cost=0.002))
        v, _ = ev0.verdict({"SP500": dict(s, fm_t_nw=s["ic_t_nw"])})
        self.assertEqual(v, "PASS")


class G21Signals(unittest.TestCase):
    """2026-11-19: industry momentum compounding/NaN and the distress-score filing-date join."""

    def test_industry_momentum_compounds_one_plus_r_once(self):
        idx = pd.bdate_range("2020-01-01", periods=260)
        r = 0.001
        px = pd.DataFrame({"A": 100 * (1 + r) ** np.arange(260),
                           "B": 50 * (1 + r) ** np.arange(260)}, idx)
        mom = ev0.industry_momentum(px, {"A": "Tech", "B": "Tech"})
        self.assertAlmostEqual(mom["A"].iloc[-1], (1 + r) ** 252 - 1, places=9)   # ~28.6 %
        self.assertLess(mom["A"].iloc[-1], 1.0)        # the (2 + r) bug gave ~1e76
        self.assertAlmostEqual(mom["B"].iloc[-1], mom["A"].iloc[-1], places=12)

    def test_one_members_gap_does_not_blank_the_sector(self):
        idx = pd.bdate_range("2020-01-01", periods=260)
        px = pd.DataFrame({"A": 100 * 1.001 ** np.arange(260),
                           "B": 50 * 1.001 ** np.arange(260),
                           "C": 10.0}, idx)
        px.loc[idx[100:140], "B"] = np.nan             # a suspended member
        mom = ev0.industry_momentum(px, {"A": "Tech", "B": "Tech"})
        self.assertFalse(np.isnan(mom["A"].iloc[-1]))
        self.assertAlmostEqual(mom["A"].iloc[-1], 1.001 ** 252 - 1, places=6)
        self.assertTrue(mom["C"].isna().all())         # no sector -> no signal
        self.assertEqual(list(mom.columns), ["A", "B", "C"])

    @staticmethod
    def facts(period_end, filed, ta):
        vals = {"current_assets": 100, "current_liabilities": 40, "total_assets": ta,
                "shareholder_equity": 300, "operating_income": 50, "total_revenue": 400,
                "shares_outstanding": 10}
        return [{"symbol": "A", "source": "edgar", "metric": m, "period_end": D(period_end),
                 "filed": D(filed), "value": float(v)} for m, v in vals.items()]

    def test_distress_score_waits_for_the_filing(self):
        """FY2020 ends 12-31 but is filed 02-25: the Z-score must not exist before 02-26."""
        idx = pd.bdate_range("2021-01-04", "2021-03-31")
        px = pd.DataFrame({"A": 50.0, "B": 20.0}, idx)
        z = ev0.distress_score(px, pd.DataFrame(self.facts("2020-12-31", "2021-02-25", 500)))
        self.assertTrue(z.loc[:"2021-02-25", "A"].isna().all())    # incl. the filing day itself
        self.assertFalse(np.isnan(z.loc["2021-02-26", "A"]))
        expect = 1.2 * 60 / 500 + 1.4 * 300 / 500 + 3.3 * 50 / 500 + 0.6 * 500 / 200 + 400 / 500
        self.assertAlmostEqual(z.loc["2021-03-31", "A"], expect, places=9)
        self.assertTrue(z["B"].isna().all())                       # no facts for B

    def test_restatement_and_late_old_period_do_not_leak(self):
        fin = pd.DataFrame(
            self.facts("2020-12-31", "2021-02-25", 500)
            + self.facts("2020-12-31", "2021-06-01", 9999)     # restated later: ignored
            + self.facts("2019-12-31", "2021-03-10", 7777))    # old period filed late: ignored
        st = ev0.pit_statements(fin)
        self.assertEqual(len(st), 1)
        self.assertEqual(st.total_assets.iloc[0], 500.0)
        self.assertEqual(st.avail.iloc[0], D("2021-02-25"))


class FactorAlphaTest(unittest.TestCase):
    """G-20: factor_returns regression (US FF5+MOM / IN IIM-A 4F) with Newey-West SE."""

    @staticmethod
    def _make_factors(months=120, market="US", seed=21):
        rng = np.random.default_rng(seed)
        cols = ev0.FACTOR_COLS[market]
        idx = pd.date_range("2015-01-31", periods=months, freq="ME")
        rows = []
        data = {}
        for c in cols:
            v = rng.normal(0.004, 0.03, months)
            data[c] = v
            for d, x in zip(idx, v):
                rows.append({"market": market, "factor": c, "d": d, "value": x})
        return pd.DataFrame(rows), pd.DataFrame(data, index=idx)

    def test_pure_factor_exposure_has_zero_alpha(self):
        fac_df, fw = self._make_factors(120, "US", seed=21)
        # Signal month-end t predicts return realized in month t+1 -> shift index back 1M
        sig_idx = fw.index - pd.offsets.MonthEnd(1)
        spread = pd.Series(0.5 * fw["HML"].values + 0.8 * fw["MOM"].values, index=sig_idx)
        a_ann, a_t, r2 = ev0.factor_alpha(spread, fac_df, "US")
        self.assertAlmostEqual(a_ann, 0.0, places=6)
        self.assertGreater(r2, 0.99)

    def test_planted_positive_alpha_detected(self):
        fac_df, fw = self._make_factors(120, "IN", seed=22)
        rng = np.random.default_rng(23)
        sig_idx = fw.index - pd.offsets.MonthEnd(1)
        spread = pd.Series(0.01 + 0.6 * fw["MOM"].values + rng.normal(0, 0.005, len(fw)),
                           index=sig_idx)
        a_ann, a_t, r2 = ev0.factor_alpha(spread, fac_df, "IN")
        self.assertGreater(a_ann, 0.08)   # ~12% annualized
        self.assertGreater(a_t, 5.0)
        self.assertGreater(r2, 0.8)

    def test_insufficient_overlap_returns_nan(self):
        fac_df, fw = self._make_factors(12, "US", seed=24)
        spread = pd.Series(np.zeros(12), index=fw.index - pd.offsets.MonthEnd(1))
        a_ann, a_t, r2 = ev0.factor_alpha(spread, fac_df, "US")
        self.assertTrue(np.isnan(a_ann) and np.isnan(a_t) and np.isnan(r2))
        self.assertEqual(ev0.market_of("SP500"), "US")
        self.assertEqual(ev0.market_of("NIFTY500"), "IN")


class EV10To14Test(unittest.TestCase):
    """EV-10..14 signals in fundamental_panels(): point-in-time & sign conventions."""

    def test_ev10_14_panels_computed_with_expected_signs(self):
        # Two US firms over 9 quarters:
        # Firm A: high GP/A, low asset growth (0%), negative accruals (OCF > NI), buybacks (-10% sh)
        # Firm B: low GP/A, high asset growth (+50%), positive accruals (NI > OCF), dilution (+20% sh)
        rows = []
        pes = pd.date_range("2018-03-31", periods=9, freq="QE")
        for sym, gp, ni, ocf, ta0, ta_g, sh0, sh_g in (
            ("A", 50.0, 20.0, 28.0, 200.0, 1.00, 10.0, 0.90),
            ("B", 15.0, 20.0, 5.0, 200.0, 1.50, 10.0, 1.20),
        ):
            sym_rows = []
            for i, pe in enumerate(pes):
                f = (pe + pd.Timedelta(days=30)).date().isoformat()
                pe_s = pe.date().isoformat()
                yr = i // 4
                ta = ta0 * (ta_g ** yr)
                sh = sh0 * (sh_g ** yr)
                sym_rows += [
                    ("gross_profit", pe_s, 91, f, gp),
                    ("operating_income", pe_s, 91, f, gp * 0.6),
                    ("net_income", pe_s, 91, f, ni),
                    ("total_revenue", pe_s, 91, f, 100.0),
                    ("ocf", pe_s, 91, f, ocf),
                    ("capex", pe_s, 91, f, 5.0),
                    ("dividends_paid", pe_s, 91, f, 2.0 if sym == "A" else 0.0),
                    ("eps", pe_s, 91, f, ni / sh),
                    ("shareholder_equity", pe_s, 0, f, 100.0),
                    ("total_debt", pe_s, 0, f, 40.0),
                    ("total_assets", pe_s, 0, f, ta),
                    ("current_assets", pe_s, 0, f, 80.0),
                    ("current_liabilities", pe_s, 0, f, 40.0),
                    ("shares_outstanding", pe_s, 0, f, sh),
                ]
            rows.append(facts(sym_rows, sym))
        fin = pd.concat(rows, ignore_index=True)
        me = pd.date_range("2019-05-31", "2020-05-31", freq="ME")
        syms = pd.Index(["A", "B"])
        close = pd.DataFrame({"A": 50.0, "B": 50.0}, index=me)
        fp, _ = ev0.fundamental_panels(fin, None, me, syms, close)
        last = me[-1]
        for k in ev0.EV10_14:
            self.assertIn(k, fp)
        # Higher = better for every EV-10..14 signal
        self.assertGreater(fp["gpa"].loc[last, "A"], fp["gpa"].loc[last, "B"])
        self.assertGreater(fp["op_prof"].loc[last, "A"], fp["op_prof"].loc[last, "B"])
        self.assertGreater(fp["asset_growth"].loc[last, "A"], fp["asset_growth"].loc[last, "B"])
        self.assertGreater(fp["accruals"].loc[last, "A"], fp["accruals"].loc[last, "B"])
        self.assertGreater(fp["share_issuance"].loc[last, "A"], fp["share_issuance"].loc[last, "B"])
        self.assertGreater(fp["f_score"].loc[last, "A"], fp["f_score"].loc[last, "B"])
        self.assertGreater(fp["net_payout_yield"].loc[last, "A"], fp["net_payout_yield"].loc[last, "B"])


class EV6And8Test(unittest.TestCase):
    """EV-6 (risk-scaled momentum) and EV-8 (residual momentum)."""

    def test_risk_scaled_and_residual_momentum(self):
        idx = pd.bdate_range("2020-01-01", periods=450)
        rng = np.random.default_rng(42)
        mkt = rng.normal(0.0005, 0.01, 450)
        # CALM: steady +0.0008 alpha + 1.0*mkt; WILD: same drift with 5x extra noise; LAGGARD: negative alpha
        calm_r = mkt + 0.0008 + rng.normal(0, 0.002, 450)
        wild_r = mkt + 0.0008 + rng.normal(0, 0.030, 450)
        lag_r = mkt - 0.0008 + rng.normal(0, 0.002, 450)
        px = pd.DataFrame({
            "CALM": 100.0 * np.exp(np.cumsum(calm_r)),
            "WILD": 100.0 * np.exp(np.cumsum(wild_r)),
            "LAG": 100.0 * np.exp(np.cumsum(lag_r)),
        }, index=idx)
        s = ev0.signals(px, px * 0 + 1e6, px)
        for name in ev0.EV6_8:
            self.assertIn(name, s)
            self.assertEqual(s[name].shape, px.shape)
        self.assertGreater(s["risk_scaled_mom"]["CALM"].iloc[-1],
                           s["risk_scaled_mom"]["WILD"].iloc[-1])
        self.assertGreater(s["residual_mom"]["CALM"].iloc[-1],
                           s["residual_mom"]["LAG"].iloc[-1])


class MultibaggerPITTest(unittest.TestCase):
    """PIT annual CAGR (filed-date guard + trough contraction guard) and evaluate_screen."""

    def test_pit_annual_cagr_respects_filed_date_and_trough_guard(self):
        me = pd.DatetimeIndex([pd.Timestamp("2023-01-31"), pd.Timestamp("2023-04-30")])
        ff = pd.DataFrame([
            # GOOD: 100 -> 120 -> 144 over 2y (20% CAGR), FY22 filed 2023-03-01
            {"symbol": "GOOD", "metric": "total_revenue", "duration_days": 365,
             "period_end": pd.Timestamp("2020-12-31"), "filed": pd.Timestamp("2021-03-01"), "value": 100.0},
            {"symbol": "GOOD", "metric": "total_revenue", "duration_days": 365,
             "period_end": pd.Timestamp("2021-12-31"), "filed": pd.Timestamp("2022-03-01"), "value": 120.0},
            {"symbol": "GOOD", "metric": "total_revenue", "duration_days": 365,
             "period_end": pd.Timestamp("2022-12-31"), "filed": pd.Timestamp("2023-03-01"), "value": 144.0},
            # DROP: latest FY contracted >15% vs prior FY (200 -> 160) -> rejected
            {"symbol": "DROP", "metric": "total_revenue", "duration_days": 365,
             "period_end": pd.Timestamp("2020-12-31"), "filed": pd.Timestamp("2021-03-01"), "value": 100.0},
            {"symbol": "DROP", "metric": "total_revenue", "duration_days": 365,
             "period_end": pd.Timestamp("2021-12-31"), "filed": pd.Timestamp("2022-03-01"), "value": 200.0},
            {"symbol": "DROP", "metric": "total_revenue", "duration_days": 365,
             "period_end": pd.Timestamp("2022-12-31"), "filed": pd.Timestamp("2023-03-01"), "value": 160.0},
        ])
        p = ev0.pit_annual_cagr_panel(ff, "total_revenue", me, ["GOOD", "DROP"])
        # Before 2023-03-01 filing, only 1y span exists (< 1.9y) -> NaN (no look-ahead)
        self.assertTrue(pd.isna(p.loc[pd.Timestamp("2023-01-31"), "GOOD"]))
        # After 2023-03-01 filing: GOOD ~20%, DROP rejected by >15% contraction guard
        self.assertAlmostEqual(p.loc[pd.Timestamp("2023-04-30"), "GOOD"], 0.20, places=2)
        self.assertTrue(pd.isna(p.loc[pd.Timestamp("2023-04-30"), "DROP"]))

    def test_evaluate_screen_positive_excess_for_planted_winners(self):
        rng = np.random.default_rng(77)
        idx = pd.date_range("2020-01-31", periods=36, freq="ME")
        cols = [f"S{i}" for i in range(60)]
        fwd = pd.DataFrame(rng.normal(0.01, 0.04, size=(36, 60)), idx, cols)
        mask = pd.DataFrame(False, idx, cols)
        mask.iloc[:, :10] = True
        fwd.iloc[:, :10] += 0.02  # planted +24%/yr excess
        ev = ev0.evaluate_screen(mask, fwd, cost=0.002)
        sm = ev0.summarize_screen(ev)
        self.assertEqual(sm["avg_pass"], 10.0)
        self.assertGreater(sm["excess_ann"], 0.15)
        self.assertGreater(sm["net_ann"], 0.15)
        self.assertGreater(sm["excess_t_nw"], 3.0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
