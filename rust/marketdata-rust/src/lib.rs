//! Shared DB connection, RSS instrumentation, and `job_runs` bookkeeping helpers
//! for the Rust pure-DB Pi CronJobs.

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

pub fn record_job_run(
    client: &mut Client,
    job_name: &str,
    started: DateTime<Utc>,
    status: &str,
    rows: i64,
    err: Option<&str>,
) {
    if let Err(e) = client.execute(
        "INSERT INTO job_runs (job_name, started_at, ended_at, status, rows_written, error) \
         VALUES ($1, $2, now(), $3, $4, $5)",
        &[&job_name, &started, &status, &rows, &err],
    ) {
        eprintln!("WARN {job_name} job_runs bookkeeping failed: {e}");
    }
}

pub fn peak_rss_mb() -> Option<f64> {
    let f = File::open("/proc/self/status").ok()?;
    for line in BufReader::new(f).lines().map_while(Result::ok) {
        if let Some(rest) = line.strip_prefix("VmHWM:") {
            let kb: f64 = rest.split_whitespace().next()?.parse().ok()?;
            return Some(kb / 1024.0);
        }
    }
    None
}

pub fn peak_rss_string() -> String {
    peak_rss_mb()
        .map(|m| format!("{m:.1}MB"))
        .unwrap_or_else(|| "n/a".to_string())
}
