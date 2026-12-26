//! Shared DB connection, RSS instrumentation, and `job_runs` bookkeeping helpers
//! for all 5 Rust pure-DB Pi CronJobs (`ta-compute`, `stock-metrics`,
//! `ml3-volatility`, `stock-screener`, `prediction-tracker`).

use chrono::{DateTime, Utc};
use postgres::{Client, NoTls};
use std::env;
use std::fs::File;
use std::io::{BufRead, BufReader};

pub fn pg_connect() -> Result<Client, String> {
    let host = env::var("PGHOST")
        .unwrap_or_else(|_| "timescaledb.market-data.svc.cluster.local".to_string());
    let user = env::var("PGUSER").unwrap_or_else(|_| "postgres".to_string());
    let password = env::var("PGPASSWORD").map_err(|_| "PGPASSWORD not set".to_string())?;
    let dbname = env::var("PGDATABASE").unwrap_or_else(|_| "postgres".to_string());
    let mut cfg = postgres::Config::new();
    cfg.host(&host)
        .user(&user)
        .password(&password)
        .dbname(&dbname);
    cfg.connect(NoTls).map_err(|e| format!("pg connect: {e}"))
}

pub fn peak_rss_mb() -> Option<f64> {
    let f = File::open("/proc/self/status").ok()?;
    for line in BufReader::new(f).lines().map_while(Result::ok) {
        if let Some(rest) = line.strip_prefix("VmHWM:") {
            let kb: f64 = rest.split_whitespace().next()?.parse().ok()?;
            return Some(((kb / 1024.0) * 100.0).round() / 100.0);
        }
    }
    None
}

pub fn peak_rss_string() -> String {
    peak_rss_mb()
        .map(|m| format!("{m:.1}MB"))
        .unwrap_or_else(|| "n/a".to_string())
}

pub fn node_name() -> Option<String> {
    env::var("NODE_NAME")
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
}

pub fn record_job_run(
    client: &mut Client,
    job_name: &str,
    started: DateTime<Utc>,
    status: &str,
    rows: i64,
    err: Option<&str>,
) {
    let rss = peak_rss_mb();
    let node = node_name();
    if let Err(e) = client.execute(
        "INSERT INTO job_runs (job_name, started_at, ended_at, status, rows_written, error, peak_rss_mb, node_name) \
         VALUES ($1, $2, now(), $3, $4, $5, $6, $7)",
        &[&job_name, &started, &status, &rows, &err, &rss, &node],
    ) {
        eprintln!("WARN {job_name} job_runs bookkeeping failed: {e:?}");
    }
}
