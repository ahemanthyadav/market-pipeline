-- Merge a hypertable's sub-year (weekly/catch-up) chunks into one chunk per calendar year
-- (TimescaleDB >= 2.18, merge_chunks is a PROCEDURE). Applied 2026-10-18 to stock_prices
-- (1962-2025: 3,382 -> 107 chunks) and index_prices (2021-2025: 300 -> 84). Rows unchanged,
-- 0 duplicates, verified.
-- Takes a verified pg-backup first. Never run it on a chunk with active writers.
-- Guard (2026-12-25): range_end <= next Jan 1 AND span < 300 days excludes any live 365-day
-- chunk whose range_start falls in :yr but spans into :yr + 1 (e.g. 2026-12-18..2027-12-18).
-- Usage (one year per call, inside the DB pod):
--   psql -v ON_ERROR_STOP=1 -v tbl=stock_prices -v yr=2026 -f 2026-10-18-merge-weekly-chunks.sql
SELECT coalesce(array_agg(format('%I.%I', chunk_schema, chunk_name) ORDER BY range_start)::text, '{}') AS arr,
       count(*) AS n
  FROM timescaledb_information.chunks
 WHERE hypertable_name = :'tbl'
   AND extract(year FROM range_start) = :yr
   AND range_end <= make_timestamptz(:yr + 1, 1, 1, 0, 0, 0, 'UTC')
   AND (range_end - range_start) < interval '300 days' \gset
SELECT (:n >= 2) AS go \gset
\if :go
CALL merge_chunks(:'arr'::regclass[]);
\echo merged :tbl :yr :n
\endif
