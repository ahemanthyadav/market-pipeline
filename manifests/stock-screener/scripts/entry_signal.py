"""Rule-based /ideas entry signal for Phase 2 scorecard tracking (pure functions, no I/O).

Mirrors ../marketview/app/signals.py's exact 3-pillar Value / Quality / Timing blend,
12 named components, vetoes, and BUY / HOLD / SELL thresholds so prediction-tracker
can snapshot daily `kind='entry_signal'` claims into `prediction_snapshots` and
measure realized 30/91/182d excess returns on `/scorecard`.

Verdict encoding for `prediction_snapshots.aux`:
  +1.0 = BUY  (blended score >= 68 and not vetoed)
   0.0 = HOLD (otherwise, or any veto active)
  -1.0 = SELL (blended score <= 42)
`prediction_snapshots.value` stores the 0-100 blended score.
"""

DEFAULT_WEIGHTS = {"value": 40, "quality": 30, "timing": 30}
BUY_AT = 68.0
SELL_AT = 42.0
MIN_COMPONENTS = 7
MIN_METHODS = 4
MIN_SECTOR_N = 8

VERDICT_CODE = {"BUY": 1.0, "HOLD": 0.0, "SELL": -1.0}

COMPONENTS = (
    ("value", "cheap_index", 0.35),
    ("value", "cheap_sector", 0.20),
    ("value", "multiples", 0.25),
    ("value", "safety_margin", 0.20),
    ("quality", "quality_factor", 0.40),
    ("quality", "piotroski", 0.25),
    ("quality", "altman", 0.20),
    ("quality", "accruals", 0.15),
    ("timing", "momentum_factor", 0.35),
    ("timing", "trend", 0.30),
    ("timing", "mom_12_1", 0.20),
    ("timing", "extension", 0.15),
)

# Column order of predictions.SNAP_ENTRY_SQL.
COLS = (
    "symbol", "universe", "sector", "close", "adj_close", "fair_value", "methods",
    "value_score", "quality_score", "momentum_score", "eligible",
    "f_score", "f_tested", "altman_zone", "accruals",
    "sma200_ratio", "sma50_ratio", "ret_12_1",
)


def _f(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def clamp(v, lo=0.0, hi=100.0):
    return max(lo, min(hi, v))


def pct_rank(sorted_vals, v):
    n = len(sorted_vals)
    if not n or v is None:
        return None
    below = sum(1 for x in sorted_vals if x < v)
    equal = sum(1 for x in sorted_vals if x == v)
    return 100.0 * (below + 0.5 * equal) / n


def _extension_score(r):
    if 0.97 <= r <= 1.05:
        return 100.0
    if r > 1.05:
        return clamp(100.0 - (r - 1.05) / 0.15 * 70.0, 30.0, 100.0)
    return clamp(100.0 - (0.97 - r) / 0.12 * 60.0, 40.0, 100.0)


def _accrual_score(a):
    if a <= 0:
        return 100.0
    if a <= 0.05:
        return 100.0 - a / 0.05 * 50.0
    return clamp(50.0 - (a - 0.05) / 0.10 * 50.0)


def blend(pillars, weights=None):
    weights = weights or DEFAULT_WEIGHTS
    num = den = 0.0
    for key, w in weights.items():
        p = pillars.get(key)
        if p is not None and w > 0:
            num += w * p
            den += w
    return num / den if den else None


def verdict(score, vetoed):
    if score is None:
        return "HOLD"
    if score >= BUY_AT:
        return "HOLD" if vetoed else "BUY"
    if score <= SELL_AT:
        return "SELL"
    return "HOLD"


def score_universe(rows):
    """Score one universe's rows (in COLS order) -> [(symbol, universe, score, verdict_code, adj_close)]."""
    recs = []
    for row in rows or []:
        r = dict(zip(COLS, row))
        close = _f(r["close"])
        fv = _f(r["fair_value"])
        r["close"] = close
        r["adj_close"] = _f(r["adj_close"])
        r["fair_value"] = fv
        r["upside"] = (round((fv / close - 1.0) * 100.0, 6)
                       if fv and close and close > 0 else None)
        recs.append(r)

    ups = sorted(r["upside"] for r in recs if r["upside"] is not None)
    sector_ups = {}
    for r in recs:
        if r["upside"] is not None:
            sector_ups.setdefault(r["sector"], []).append(r["upside"])
    for peers in sector_ups.values():
        peers.sort()

    out = []
    for r in recs:
        comp = {}

        def put(key, val):
            if val is not None:
                comp[key] = round(clamp(val), 1)

        up = r["upside"]
        if up is not None:
            put("cheap_index", pct_rank(ups, up))
            peers = sector_ups.get(r["sector"], [])
            if len(peers) >= MIN_SECTOR_N:
                put("cheap_sector", pct_rank(peers, up))
            put("safety_margin", 50.0 + up)
        vs = _f(r["value_score"])
        if vs is not None:
            put("multiples", vs * 100.0)

        qs = _f(r["quality_score"])
        if qs is not None:
            put("quality_factor", qs * 100.0)
        fs, ft = _f(r["f_score"]), _f(r["f_tested"])
        if fs is not None and ft and ft >= 4:
            put("piotroski", fs / ft * 100.0)
        zone = r["altman_zone"]
        if zone in ("safe", "grey", "distress"):
            put("altman", {"safe": 100.0, "grey": 50.0, "distress": 0.0}[zone])
        acc = _f(r["accruals"])
        if acc is not None:
            put("accruals", _accrual_score(acc))

        ms = _f(r["momentum_score"])
        if ms is not None:
            put("momentum_factor", ms * 100.0)
        s200 = _f(r["sma200_ratio"])
        if s200 is not None and s200 > 0:
            put("trend", 50.0 + (s200 - 1.0) * 250.0)
        r121 = _f(r["ret_12_1"])
        if r121 is not None:
            put("mom_12_1", 50.0 + r121 * 100.0)
        s50 = _f(r["sma50_ratio"])
        if s50 is not None and s50 > 0:
            put("extension", _extension_score(s50))

        pillars = {}
        for pillar in DEFAULT_WEIGHTS:
            num = den = 0.0
            for p, key, w in COMPONENTS:
                if p == pillar and key in comp:
                    num += w * comp[key]
                    den += w
            pillars[pillar] = round(num / den, 1) if den else None

        v_p, q_p = pillars["value"], pillars["quality"]
        methods = r["methods"] or 0
        vetoed = (
            zone == "distress"
            or (v_p is not None and q_p is not None and v_p >= 60 and q_p < 35)
            or methods < MIN_METHODS
            or r["eligible"] is not True
            or len(comp) < MIN_COMPONENTS
        )
        sc = blend(pillars)
        if sc is None:
            continue
        v = verdict(sc, vetoed)
        out.append((r["symbol"], r["universe"], round(sc, 1), VERDICT_CODE[v], r["adj_close"]))
    return out
