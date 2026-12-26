//! Rust incremental rewrite of manifests/stock-screener/scripts/predictions.py
//! + manifests/stock-screener/scripts/entry_signal.py.
//!
//! Two passes in one run:
//! 1. SNAPSHOT: write latest + missed-7d `screener_rank`, `valuation_upside`, and
//!    `entry_signal` rows into `prediction_snapshots` via bulk UNNEST writes.
//! 2. RESOLVE: batch-fetch all needed base/target `stock_prices.adj_close` and
//!    benchmark `index_prices.close` via lateral UNNEST queries (eliminating N+1
//!    SQL round-trips) and bulk-insert resolved 30/91/182d outcomes into
//!    `prediction_outcomes ON CONFLICT DO NOTHING`.

use chrono::{DateTime, Duration, TimeZone, Utc};
use marketdata_rust::{peak_rss_string, pg_connect, record_job_run};
use postgres::Client;
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::process;
use std::time::Instant;

const HORIZONS: [i32; 3] = [30, 91, 182];
const BUY_AT: f64 = 68.0;
const SELL_AT: f64 = 42.0;
const MIN_COMPONENTS: usize = 7;
const MIN_METHODS: i32 = 4;
const MIN_SECTOR_N: usize = 8;

fn bench_ticker(universe: &str) -> Option<&'static str> {
    match universe {
        "SP500" => Some("^GSPC"),
        "NIFTY500" | "NIFTYMICROCAP250" => Some("^CRSLDX"),
        "SP400" => Some("^SP400"),
        "SP600" => Some("^SP600"),
        _ => None,
    }
}

/// Round to `decimals` places matching Python's `round(x, decimals)` (exact decimal
/// representation of the IEEE-754 f64 with round-half-to-even).
#[inline]
fn py_round(x: f64, decimals: usize) -> f64 {
    format!("{x:.decimals$}").parse::<f64>().unwrap_or(x)
}

#[inline]
fn clamp(v: f64, lo: f64, hi: f64) -> f64 {
    v.clamp(lo, hi)
}

fn entry_pct_rank(sorted: &[f64], v: f64) -> f64 {
    let n = sorted.len();
    let below = sorted.partition_point(|&x| x < v);
    let end = sorted.partition_point(|&x| x <= v);
    let equal = end - below;
    100.0 * (below as f64 + 0.5 * equal as f64) / (n as f64)
}

fn extension_score(r: f64) -> f64 {
    if (0.97..=1.05).contains(&r) {
        100.0
    } else if r > 1.05 {
        clamp(100.0 - (r - 1.05) / 0.15 * 70.0, 30.0, 100.0)
    } else {
        clamp(100.0 - (0.97 - r) / 0.12 * 60.0, 40.0, 100.0)
    }
}

fn accrual_score(a: f64) -> f64 {
    if a <= 0.0 {
        100.0
    } else if a <= 0.05 {
        100.0 - a / 0.05 * 50.0
    } else {
        clamp(50.0 - (a - 0.05) / 0.10 * 50.0, 0.0, 100.0)
    }
}

struct EntryInput {
    symbol: String,
    universe: String,
    sector: String,
    close: Option<f64>,
    adj_close: Option<f64>,
    fair_value: Option<f64>,
    methods: i32,
    value_score: Option<f64>,
    quality_score: Option<f64>,
    momentum_score: Option<f64>,
    eligible: Option<bool>,
    f_score: Option<i16>,
    f_tested: Option<i16>,
    altman_zone: Option<String>,
    accruals: Option<f64>,
    sma200_ratio: Option<f64>,
    sma50_ratio: Option<f64>,
    ret_12_1: Option<f64>,
}

/// Exact port of `entry_signal.score_universe(rows)`.
fn score_entry_universe(rows: &[EntryInput]) -> Vec<(String, String, f64, f64, Option<f64>)> {
    let upsides: Vec<Option<f64>> = rows
        .iter()
        .map(|r| match (r.fair_value, r.close) {
            (Some(fv), Some(c)) if fv.is_finite() && c.is_finite() && fv != 0.0 && c > 0.0 => {
                Some(py_round((fv / c - 1.0) * 100.0, 6))
            }
            _ => None,
        })
        .collect();

    let mut ups: Vec<f64> = upsides.iter().copied().flatten().collect();
    ups.sort_by(|a, b| a.total_cmp(b));

    let mut sector_ups: HashMap<&str, Vec<f64>> = HashMap::new();
    for (r, &up) in rows.iter().zip(&upsides) {
        if let Some(u) = up {
            sector_ups.entry(r.sector.as_str()).or_default().push(u);
        }
    }
    for v in sector_ups.values_mut() {
        v.sort_by(|a, b| a.total_cmp(b));
    }

    let mut out = Vec::with_capacity(rows.len());
    for (r, &up_opt) in rows.iter().zip(&upsides) {
        let mut comp: HashMap<&'static str, f64> = HashMap::with_capacity(12);
        let mut put = |k: &'static str, v: f64| {
            if v.is_finite() {
                comp.insert(k, py_round(clamp(v, 0.0, 100.0), 1));
            }
        };

        if let Some(up) = up_opt {
            if !ups.is_empty() {
                put("cheap_index", entry_pct_rank(&ups, up));
            }
            if let Some(peers) = sector_ups.get(r.sector.as_str()) {
                if peers.len() >= MIN_SECTOR_N {
                    put("cheap_sector", entry_pct_rank(peers, up));
                }
            }
            put("safety_margin", 50.0 + up);
        }
        if let Some(vs) = r.value_score {
            put("multiples", vs * 100.0);
        }
        if let Some(qs) = r.quality_score {
            put("quality_factor", qs * 100.0);
        }
        if let (Some(fs), Some(ft)) = (r.f_score, r.f_tested) {
            if ft >= 4 {
                put("piotroski", (f64::from(fs) / f64::from(ft)) * 100.0);
            }
        }
        if let Some(zone) = r.altman_zone.as_deref() {
            match zone {
                "safe" => put("altman", 100.0),
                "grey" => put("altman", 50.0),
                "distress" => put("altman", 0.0),
                _ => {}
            }
        }
        if let Some(acc) = r.accruals {
            put("accruals", accrual_score(acc));
        }
        if let Some(ms) = r.momentum_score {
            put("momentum_factor", ms * 100.0);
        }
        if let Some(s200) = r.sma200_ratio {
            if s200 > 0.0 {
                put("trend", 50.0 + (s200 - 1.0) * 250.0);
            }
        }
        if let Some(r121) = r.ret_12_1 {
            put("mom_12_1", 50.0 + r121 * 100.0);
        }
        if let Some(s50) = r.sma50_ratio {
            if s50 > 0.0 {
                put("extension", extension_score(s50));
            }
        }

        let pillar_avg = |items: &[(&str, f64)]| -> Option<f64> {
            let (mut num, mut den) = (0.0, 0.0);
            for &(k, w) in items {
                if let Some(&v) = comp.get(k) {
                    num += w * v;
                    den += w;
                }
            }
            if den > 0.0 {
                Some(py_round(num / den, 1))
            } else {
                None
            }
        };

        let v_p = pillar_avg(&[
            ("cheap_index", 0.35),
            ("cheap_sector", 0.20),
            ("multiples", 0.25),
            ("safety_margin", 0.20),
        ]);
        let q_p = pillar_avg(&[
            ("quality_factor", 0.40),
            ("piotroski", 0.25),
            ("altman", 0.20),
            ("accruals", 0.15),
        ]);
        let t_p = pillar_avg(&[
            ("momentum_factor", 0.35),
            ("trend", 0.30),
            ("mom_12_1", 0.20),
            ("extension", 0.15),
        ]);

        let (mut bnum, mut bden) = (0.0, 0.0);
        for (p, w) in [(v_p, 40.0), (q_p, 30.0), (t_p, 30.0)] {
            if let Some(pv) = p {
                bnum += w * pv;
                bden += w;
            }
        }
        if bden == 0.0 {
            continue;
        }
        let sc = bnum / bden;

        let vetoed = r.altman_zone.as_deref() == Some("distress")
            || matches!((v_p, q_p), (Some(vp), Some(qp)) if vp >= 60.0 && qp < 35.0)
            || r.methods < MIN_METHODS
            || r.eligible != Some(true)
            || comp.len() < MIN_COMPONENTS;

        let v_code = if sc >= BUY_AT {
            if vetoed { 0.0 } else { 1.0 }
        } else if sc <= SELL_AT {
            -1.0
        } else {
            0.0
        };
        out.push((
            r.symbol.clone(),
            r.universe.clone(),
            py_round(sc, 1),
            v_code,
            r.adj_close,
        ));
    }
    out
}

struct SnapRow {
    kind: &'static str,
    symbol: String,
    universe: String,
    ts: DateTime<Utc>,
    value: Option<f64>,
    aux: Option<f64>,
    close: Option<f64>,
}

fn collect_dates(
    client: &mut Client,
    table: &str,
    kind: &str,
) -> Result<Vec<DateTime<Utc>>, String> {
    let mut dates = BTreeSet::new();
    let latest_sql = format!("SELECT max(ts) FROM {table} WHERE ts >= now() - interval '4 days'");
    let latest: Option<DateTime<Utc>> = client
        .query_one(&latest_sql, &[])
        .map_err(|e| format!("latest {table}: {e}"))?
        .get(0);
    if let Some(ts) = latest {
        dates.insert(ts);
    } else if kind != "entry_signal" {
        println!("WARN no fresh {table} rows — {kind} latest skipped");
    }

    let missing_sql = format!(
        "SELECT DISTINCT s.ts FROM {table} s \
         WHERE s.ts >= now() - interval '7 days' \
           AND NOT EXISTS ( \
             SELECT 1 FROM prediction_snapshots ps \
             WHERE ps.kind = $1 AND ps.ts = s.ts \
           ) \
         ORDER BY s.ts"
    );
    let mrows = client
        .query(&missing_sql, &[&kind])
        .map_err(|e| format!("missing {kind}: {e}"))?;
    for row in mrows {
        let ts: Option<DateTime<Utc>> = row.get(0);
        if let Some(t) = ts {
            dates.insert(t);
        }
    }
    Ok(dates.into_iter().collect())
}

fn snapshot(client: &mut Client) -> Result<i64, String> {
    let mut rows: Vec<SnapRow> = Vec::new();

    // 1. screener_rank
    for ts in collect_dates(client, "stock_scores", "screener_rank")? {
        let qrows = client
            .query(
                "SELECT s.symbol, s.universe, s.rank::double precision, s.composite, p.adj_close \
                 FROM stock_scores s \
                 JOIN LATERAL ( \
                   SELECT adj_close FROM stock_prices \
                   WHERE symbol = s.symbol AND ts >= s.ts - interval '10 days' AND ts <= s.ts \
                   ORDER BY ts DESC LIMIT 1 \
                 ) p ON TRUE \
                 WHERE s.ts = $1 AND s.eligible AND s.rank IS NOT NULL",
                &[&ts],
            )
            .map_err(|e| format!("snap scores: {e}"))?;
        for r in qrows {
            rows.push(SnapRow {
                kind: "screener_rank",
                symbol: r.get(0),
                universe: r.get(1),
                ts,
                value: r.get(2),
                aux: r.get(3),
                close: r.get(4),
            });
        }
    }

    // 2. valuation_upside
    for ts in collect_dates(client, "stock_valuations", "valuation_upside")? {
        let qrows = client
            .query(
                "SELECT v.symbol, v.universe, v.upside_pct, v.fair_value, p.adj_close \
                 FROM stock_valuations v \
                 JOIN LATERAL ( \
                   SELECT adj_close FROM stock_prices \
                   WHERE symbol = v.symbol AND ts >= v.ts - interval '10 days' AND ts <= v.ts \
                   ORDER BY ts DESC LIMIT 1 \
                 ) p ON TRUE \
                 WHERE v.ts = $1 AND v.fair_value IS NOT NULL",
                &[&ts],
            )
            .map_err(|e| format!("snap valuations: {e}"))?;
        for r in qrows {
            rows.push(SnapRow {
                kind: "valuation_upside",
                symbol: r.get(0),
                universe: r.get(1),
                ts,
                value: r.get(2),
                aux: r.get(3),
                close: r.get(4),
            });
        }
    }

    // 3. entry_signal
    for ts in collect_dates(client, "stock_valuations", "entry_signal")? {
        let qrows = client
            .query(
                "SELECT c.symbol, v.universe, coalesce(c.sector, '_default'), \
                        coalesce(p.close, v.close), p.adj_close, v.fair_value, v.methods, \
                        s.value_score, s.quality_score, s.momentum_score, s.eligible, \
                        m.piotroski_f_score, m.piotroski_f_tested, m.altman_zone, m.operating_accruals, \
                        d.sma200, d.sma50, d.ret_12_1 \
                 FROM stock_valuations v \
                 JOIN universe_constituents c ON c.symbol = v.symbol AND c.universe = v.universe \
                 LEFT JOIN LATERAL ( \
                   SELECT close, adj_close FROM stock_prices \
                   WHERE symbol = v.symbol AND ts >= v.ts - interval '10 days' AND ts <= v.ts \
                   ORDER BY ts DESC LIMIT 1 \
                 ) p ON TRUE \
                 LEFT JOIN LATERAL ( \
                   SELECT value_score, quality_score, momentum_score, eligible FROM stock_scores \
                   WHERE symbol = v.symbol AND universe = v.universe \
                     AND ts >= v.ts - interval '7 days' AND ts <= v.ts \
                   ORDER BY ts DESC LIMIT 1 \
                 ) s ON TRUE \
                 LEFT JOIN LATERAL ( \
                   SELECT piotroski_f_score, piotroski_f_tested, altman_zone, operating_accruals \
                   FROM stock_scientific_metrics \
                   WHERE symbol = v.symbol AND ts >= v.ts - interval '10 days' AND ts <= v.ts \
                   ORDER BY ts DESC LIMIT 1 \
                 ) m ON TRUE \
                 LEFT JOIN LATERAL ( \
                   SELECT max(value) FILTER (WHERE metric = 'sma200_ratio') AS sma200, \
                          max(value) FILTER (WHERE metric = 'sma50_ratio') AS sma50, \
                          max(value) FILTER (WHERE metric = 'ret_12_1') AS ret_12_1 \
                   FROM ( \
                     SELECT DISTINCT ON (metric) metric, value \
                     FROM stock_metrics_daily \
                     WHERE symbol = v.symbol \
                       AND metric IN ('sma200_ratio', 'sma50_ratio', 'ret_12_1') \
                       AND ts >= v.ts - interval '10 days' AND ts <= v.ts \
                     ORDER BY metric, ts DESC \
                   ) t \
                 ) d ON TRUE \
                 WHERE v.ts = $1 AND v.fair_value IS NOT NULL",
                &[&ts],
            )
            .map_err(|e| format!("snap entry: {e}"))?;

        let mut by_uni: BTreeMap<String, Vec<EntryInput>> = BTreeMap::new();
        for r in qrows {
            let uni: String = r.get(1);
            by_uni.entry(uni.clone()).or_default().push(EntryInput {
                symbol: r.get(0),
                universe: uni,
                sector: r.get(2),
                close: r.get(3),
                adj_close: r.get(4),
                fair_value: r.get(5),
                methods: r.get(6),
                value_score: r.get(7),
                quality_score: r.get(8),
                momentum_score: r.get(9),
                eligible: r.get(10),
                f_score: r.get(11),
                f_tested: r.get(12),
                altman_zone: r.get(13),
                accruals: r.get(14),
                sma200_ratio: r.get(15),
                sma50_ratio: r.get(16),
                ret_12_1: r.get(17),
            });
        }
        for uni_rows in by_uni.values() {
            for (s, u, sc, vc, adj) in score_entry_universe(uni_rows) {
                rows.push(SnapRow {
                    kind: "entry_signal",
                    symbol: s,
                    universe: u,
                    ts,
                    value: Some(sc),
                    aux: Some(vc),
                    close: adj,
                });
            }
        }
    }

    if rows.is_empty() {
        return Ok(0);
    }

    // Deduplicate on PK (kind, symbol, ts) — last wins (matches Python's multi-universe symbols if any)
    let mut dedup: BTreeMap<(&'static str, String, DateTime<Utc>), SnapRow> = BTreeMap::new();
    for r in rows {
        dedup.insert((r.kind, r.symbol.clone(), r.ts), r);
    }
    let rows: Vec<SnapRow> = dedup.into_values().collect();

    let mut kind_ts: BTreeSet<(&'static str, DateTime<Utc>)> = BTreeSet::new();
    for r in &rows {
        kind_ts.insert((r.kind, r.ts));
    }

    let mut tx = client.transaction().map_err(|e| format!("snap tx: {e}"))?;
    for (k, t) in kind_ts {
        tx.execute(
            "DELETE FROM prediction_snapshots WHERE kind = $1 AND ts = $2",
            &[&k, &t],
        )
        .map_err(|e| format!("snap del {k}: {e}"))?;
    }
    for chunk in rows.chunks(2000) {
        let kinds: Vec<&str> = chunk.iter().map(|r| r.kind).collect();
        let syms: Vec<&str> = chunk.iter().map(|r| r.symbol.as_str()).collect();
        let unis: Vec<&str> = chunk.iter().map(|r| r.universe.as_str()).collect();
        let tss: Vec<DateTime<Utc>> = chunk.iter().map(|r| r.ts).collect();
        let vals: Vec<Option<f64>> = chunk.iter().map(|r| r.value).collect();
        let auxs: Vec<Option<f64>> = chunk.iter().map(|r| r.aux).collect();
        let closes: Vec<Option<f64>> = chunk.iter().map(|r| r.close).collect();
        tx.execute(
            "INSERT INTO prediction_snapshots (kind, symbol, universe, ts, value, aux, close) \
             SELECT * FROM unnest(\
               $1::text[], $2::text[], $3::text[], $4::timestamptz[], \
               $5::float8[], $6::float8[], $7::float8[])",
            &[&kinds, &syms, &unis, &tss, &vals, &auxs, &closes],
        )
        .map_err(|e| format!("snap ins: {e}"))?;
    }
    tx.commit().map_err(|e| format!("snap commit: {e}"))?;
    Ok(rows.len() as i64)
}

struct DueRow {
    kind: String,
    symbol: String,
    universe: String,
    ts: DateTime<Utc>,
    stored_close: f64,
    horizon: i32,
}

fn resolve(client: &mut Client, today: DateTime<Utc>) -> Result<i64, String> {
    let hors: &[i32] = &HORIZONS;
    let qrows = client
        .query(
            "SELECT s.kind, s.symbol, s.universe, s.ts, s.close, h.horizon \
             FROM prediction_snapshots s \
             CROSS JOIN (SELECT unnest($1::int4[]) AS horizon) h \
             LEFT JOIN prediction_outcomes o \
               ON o.kind = s.kind AND o.symbol = s.symbol AND o.ts = s.ts \
              AND o.horizon_days = h.horizon \
             WHERE o.symbol IS NULL AND s.close IS NOT NULL AND s.close > 0 \
               AND s.ts + h.horizon * interval '1 day' <= $2",
            &[&hors, &today],
        )
        .map_err(|e| format!("due query: {e}"))?;

    if qrows.is_empty() {
        return Ok(0);
    }

    let due: Vec<DueRow> = qrows
        .into_iter()
        .map(|r| DueRow {
            kind: r.get(0),
            symbol: r.get(1),
            universe: r.get(2),
            ts: r.get(3),
            stored_close: r.get(4),
            horizon: r.get(5),
        })
        .collect();

    // Batch-fetch ALL needed (symbol, date) prices and (bench_ticker, date) closes in bulk
    let mut px_keys: HashSet<(String, DateTime<Utc>)> = HashSet::with_capacity(due.len() * 2);
    let mut bench_keys: HashSet<(&'static str, DateTime<Utc>)> = HashSet::new();
    for d in &due {
        let target = d.ts + Duration::days(i64::from(d.horizon));
        px_keys.insert((d.symbol.clone(), d.ts));
        px_keys.insert((d.symbol.clone(), target));
        if let Some(b) = bench_ticker(&d.universe) {
            bench_keys.insert((b, d.ts));
            bench_keys.insert((b, target));
        }
    }

    let px_vec: Vec<(String, DateTime<Utc>)> = px_keys.into_iter().collect();
    let mut px_cache: HashMap<(String, DateTime<Utc>), Option<f64>> =
        HashMap::with_capacity(px_vec.len());
    for chunk in px_vec.chunks(2000) {
        let syms: Vec<&str> = chunk.iter().map(|(s, _)| s.as_str()).collect();
        let dts: Vec<DateTime<Utc>> = chunk.iter().map(|(_, t)| *t).collect();
        let prows = client
            .query(
                "SELECT u.symbol, u.d, p.adj_close \
                 FROM unnest($1::text[], $2::timestamptz[]) AS u(symbol, d) \
                 LEFT JOIN LATERAL ( \
                   SELECT adj_close FROM stock_prices \
                   WHERE symbol = u.symbol AND ts >= u.d - interval '10 days' AND ts <= u.d \
                   ORDER BY ts DESC LIMIT 1 \
                 ) p ON TRUE",
                &[&syms, &dts],
            )
            .map_err(|e| format!("batch px lookup: {e}"))?;
        for r in prows {
            let s: String = r.get(0);
            let t: DateTime<Utc> = r.get(1);
            let px: Option<f64> = r.get(2);
            px_cache.insert((s, t), px);
        }
    }

    let bench_vec: Vec<(&'static str, DateTime<Utc>)> = bench_keys.into_iter().collect();
    let mut bench_px: HashMap<(&'static str, DateTime<Utc>), Option<f64>> =
        HashMap::with_capacity(bench_vec.len());
    if !bench_vec.is_empty() {
        let tickers: Vec<&str> = bench_vec.iter().map(|(b, _)| *b).collect();
        let dts: Vec<DateTime<Utc>> = bench_vec.iter().map(|(_, t)| *t).collect();
        let brows = client
            .query(
                "SELECT u.ticker, u.d, p.close \
                 FROM unnest($1::text[], $2::timestamptz[]) AS u(ticker, d) \
                 LEFT JOIN LATERAL ( \
                   SELECT close FROM index_prices \
                   WHERE ticker = u.ticker AND ts >= u.d - interval '10 days' AND ts <= u.d \
                   ORDER BY ts DESC LIMIT 1 \
                 ) p ON TRUE",
                &[&tickers, &dts],
            )
            .map_err(|e| format!("batch bench lookup: {e}"))?;
        for r in brows {
            let tk: String = r.get(0);
            let t: DateTime<Utc> = r.get(1);
            let c: Option<f64> = r.get(2);
            let static_tk: Option<&'static str> = match tk.as_str() {
                "^GSPC" => Some("^GSPC"),
                "^CRSLDX" => Some("^CRSLDX"),
                "^SP400" => Some("^SP400"),
                "^SP600" => Some("^SP600"),
                _ => None,
            };
            if let Some(stk) = static_tk {
                bench_px.insert((stk, t), c);
            }
        }
    }

    let mut out_kinds: Vec<String> = Vec::with_capacity(due.len());
    let mut out_syms: Vec<String> = Vec::with_capacity(due.len());
    let mut out_tss: Vec<DateTime<Utc>> = Vec::with_capacity(due.len());
    let mut out_hors: Vec<i32> = Vec::with_capacity(due.len());
    let mut out_rets: Vec<f64> = Vec::with_capacity(due.len());
    let mut out_brets: Vec<Option<f64>> = Vec::with_capacity(due.len());

    for d in due {
        let target = d.ts + Duration::days(i64::from(d.horizon));
        let Some(px) = px_cache
            .get(&(d.symbol.clone(), target))
            .copied()
            .flatten()
        else {
            continue;
        };
        let base = px_cache
            .get(&(d.symbol.clone(), d.ts))
            .copied()
            .flatten()
            .filter(|&b| b > 0.0)
            .unwrap_or(d.stored_close);
        if !(base > 0.0) {
            continue;
        }
        let bret = bench_ticker(&d.universe).and_then(|b| {
            let b0 = bench_px.get(&(b, d.ts)).copied().flatten()?;
            let b1 = bench_px.get(&(b, target)).copied().flatten()?;
            if b0 != 0.0 {
                Some(b1 / b0 - 1.0)
            } else {
                None
            }
        });
        out_kinds.push(d.kind);
        out_syms.push(d.symbol);
        out_tss.push(d.ts);
        out_hors.push(d.horizon);
        out_rets.push(px / base - 1.0);
        out_brets.push(bret);
    }

    if out_kinds.is_empty() {
        return Ok(0);
    }

    let total = out_kinds.len();
    let mut tx = client.transaction().map_err(|e| format!("resolve tx: {e}"))?;
    let mut i = 0;
    while i < total {
        let end = (i + 2000).min(total);
        let ks: Vec<&str> = out_kinds[i..end].iter().map(String::as_str).collect();
        let ss: Vec<&str> = out_syms[i..end].iter().map(String::as_str).collect();
        tx.execute(
            "INSERT INTO prediction_outcomes \
             (kind, symbol, ts, horizon_days, realized_ret, bench_ret) \
             SELECT * FROM unnest(\
               $1::text[], $2::text[], $3::timestamptz[], $4::int4[], $5::float8[], $6::float8[]) \
             ON CONFLICT DO NOTHING",
            &[
                &ks,
                &ss,
                &&out_tss[i..end],
                &&out_hors[i..end],
                &&out_rets[i..end],
                &&out_brets[i..end],
            ],
        )
        .map_err(|e| format!("resolve ins: {e}"))?;
        i = end;
    }
    tx.commit().map_err(|e| format!("resolve commit: {e}"))?;
    Ok(total as i64)
}

fn run_db() -> Result<i64, String> {
    let t0 = Instant::now();
    let started = Utc::now();
    let today = Utc
        .from_utc_datetime(&started.date_naive().and_hms_opt(0, 0, 0).unwrap());

    let mut client = pg_connect()?;
    let snapped = snapshot(&mut client)?;
    let resolved = resolve(&mut client, today)?;
    let total = snapped + resolved;
    let wall_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let rss_s = peak_rss_string();
    println!(
        "PREDICTIONS-OK snapshots={snapped} resolved={resolved} wall_ms={wall_ms:.1} peak_rss={rss_s}"
    );
    record_job_run(&mut client, "prediction-tracker", started, "ok", total, None);
    Ok(total)
}

fn main() {
    if let Err(e) = run_db() {
        eprintln!("ERROR: {e}");
        process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn entry_signal_buy_and_veto_match_python() {
        let mk = |sym: &str, fv: f64, zone: &str, elig: bool| EntryInput {
            symbol: sym.to_string(),
            universe: "SP500".to_string(),
            sector: "Tech".to_string(),
            close: Some(100.0),
            adj_close: Some(100.0),
            fair_value: Some(fv),
            methods: 6,
            value_score: Some(0.85),
            quality_score: Some(0.85),
            momentum_score: Some(0.80),
            eligible: Some(elig),
            f_score: Some(8),
            f_tested: Some(9),
            altman_zone: Some(zone.to_string()),
            accruals: Some(-0.02),
            sma200_ratio: Some(1.10),
            sma50_ratio: Some(1.01),
            ret_12_1: Some(0.25),
        };
        let rows = vec![
            mk("GOOD", 140.0, "safe", true),
            mk("VETOED", 140.0, "distress", true),
            mk("INELIG", 140.0, "safe", false),
        ];
        let out = score_entry_universe(&rows);
        assert_eq!(out.len(), 3);
        assert_eq!(out[0].3, 1.0); // BUY
        assert_eq!(out[1].3, 0.0); // distress veto -> HOLD
        assert_eq!(out[2].3, 0.0); // ineligible veto -> HOLD
    }

    #[test]
    fn extension_and_accrual_boundaries() {
        assert!((extension_score(1.0) - 100.0).abs() < 1e-12);
        assert!((extension_score(1.20) - 30.0).abs() < 1e-12);
        assert!((accrual_score(-0.01) - 100.0).abs() < 1e-12);
        assert!((accrual_score(0.05) - 50.0).abs() < 1e-12);
        assert!((accrual_score(0.20) - 0.0).abs() < 1e-12);
    }
}
