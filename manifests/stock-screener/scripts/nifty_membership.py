"""EV-1 (India): point-in-time NIFTY 500 membership into index_membership.

Companion to membership_history.py (ADR 0025, S&P 500). NSE Indices publishes
semi-annual reconstitution circulars (effective end of March and September) as PDFs
plus the live current constituent list CSV. This module:

1. Reads current NIFTY 500 constituents from NSE's official CSV
   (ind_nifty500list.csv) or a local file.
2. Parses historical inclusion/exclusion change events from:
   - a normalized CSV change log (columns: effective_date, action, symbol), and/or
   - NSE reconstitution circular text/PDF extracts containing NIFTY 500
     Excluded / Included replacement tables.
3. Reconstructs point-in-time (symbol, added, removed) intervals using the same
   forward/backward sweep and drift guard as membership_history.py, writing
   idempotently to index_membership for (universe='NIFTY500', source='nse_reconstitution').

Usage:
  # Load from local NSE reconstitution CSV / text folder into DB:
  python nifty_membership.py --changes path/to/nifty500_changes.csv
  python nifty_membership.py --circulars-dir path/to/nse_circulars/
  # Seed current snapshot only (or combine with universe_membership_snapshots):
  python nifty_membership.py --from-snapshots
"""

import argparse
import csv
import io
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from mdjob import connect, job_run

UA = {"User-Agent": "market-data-pipeline/1.0 (homelab research)"}
NIFTY500_CSV_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
FLOOR = date(1900, 1, 1)
SOURCE = "nse_reconstitution"
UNIVERSE = "NIFTY500"

DATE_RE = re.compile(
    r"(?:effective\s+(?:from|date)\s*[:\-]?\s*)?"
    r"(\d{4}-\d{2}-\d{2}|\d{1,2}[-/ ]\w{3,9}[-/ ]\d{4}|\w{3,9}\s+\d{1,2},?\s+\d{4})",
    re.I,
)
SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9&\-]{0,19}$")


def norm(symbol):
    """NSE bare symbol -> Yahoo .NS form, skipping demerger DUMMY* placeholders."""
    s = (symbol or "").strip().upper()
    if not s or s.startswith("DUMMY"):
        return None
    if s.endswith(".NS"):
        return s
    return s + ".NS"


def parse_date(text):
    """Parse common NSE circular / ISO date formats into a date object."""
    s = re.sub(r"\s+", " ", (text or "").strip()).replace(",", "")
    for fmt in ("%Y-%m-%d", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y",
                "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognized date: {text!r}")


def parse_current_csv(text):
    """Parse NSE ind_nifty500list.csv -> {symbol.NS: FLOOR}."""
    out = {}
    reader = csv.DictReader(io.StringIO(text))
    sym_col = None
    for name in (reader.fieldnames or []):
        if name.strip().lower() in ("symbol", "ticker"):
            sym_col = name
            break
    if not sym_col:
        raise ValueError("NSE constituent CSV missing Symbol column")
    for row in reader:
        sym = norm(row.get(sym_col))
        if sym:
            out[sym] = FLOOR
    return out


def parse_changes_csv(text):
    """Parse a normalized change-log CSV (effective_date, action, symbol) -> [(date, action, sym)]."""
    events = []
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        low = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        dt_s = low.get("effective_date") or low.get("date")
        act = (low.get("action") or "").lower()
        if act in ("added", "inclusion", "included", "in"):
            act = "add"
        elif act in ("removed", "exclusion", "excluded", "out"):
            act = "remove"
        sym = norm(low.get("symbol") or low.get("ticker"))
        if dt_s and act in ("add", "remove") and sym:
            events.append((parse_date(dt_s), act, sym))
    return events


def parse_circular_text(text):
    """Extract NIFTY 500 replacement events from an NSE reconstitution press-release text.

    Handles standard NSE circular format where a section headed 'NIFTY 500' lists
    paired or separate Excluded / Included rows after an 'effective from <Date>' line.
    Returns [(effective_date, 'add'|'remove', 'SYM.NS')].
    """
    eff_date = None
    for m in DATE_RE.finditer(text):
        raw = m.group(1)
        try:
            eff_date = parse_date(raw)
            if "effective" in m.group(0).lower():
                break
        except ValueError:
            continue
    if eff_date is None:
        return []

    events = []
    in_500 = False
    mode = None  # 'paired' | 'remove' | 'add'
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        up = line.upper()
        if "NIFTY 500" in up and not any(k in up for k in ("MULTICAP", "LARGEMIDCAP", "EX-")):
            in_500 = True
            mode = None
            continue
        if in_500 and re.match(r"^(?:ANNEXURE|\d+\.\s*)?NIFTY\s+(?!500\b)", up):
            in_500 = False
            mode = None
            continue
        if not in_500:
            continue
        if "EXCLUDED" in up and "INCLUDED" in up:
            mode = "paired"
            continue
        if up.startswith("EXCLUDED") or up == "EXCLUSIONS":
            mode = "remove"
            continue
        if up.startswith("INCLUDED") or up == "INCLUSIONS":
            mode = "add"
            continue

        tokens = [t.strip(" ,;|") for t in re.split(r"[\t|]+|\s{2,}", line) if t.strip(" ,;|")]
        if mode == "paired" and len(tokens) >= 2:
            # Find symbol-like tokens: first symbol is excluded, last symbol is included
            syms = [t for t in tokens if SYMBOL_RE.match(t) and t not in ("SR", "NO", "LTD", "LIMITED")]
            if len(syms) >= 2:
                rem, add = norm(syms[0]), norm(syms[-1])
                if rem:
                    events.append((eff_date, "remove", rem))
                if add:
                    events.append((eff_date, "add", add))
        elif mode in ("add", "remove"):
            for t in tokens:
                if SYMBOL_RE.match(t) and t not in ("SR", "NO", "LTD", "LIMITED", "SYMBOL"):
                    sym = norm(t)
                    if sym:
                        events.append((eff_date, mode, sym))
                        break
    return events


def events_from_snapshots(snapshots):
    """Derive add/remove events from ordered [(snapshot_date, set_of_symbols)] (G-2a table)."""
    ordered = sorted(snapshots, key=lambda x: x[0])
    events = []
    for (_, prev_syms), (cur_dt, cur_syms) in zip(ordered, ordered[1:]):
        for s in sorted(cur_syms - prev_syms):
            events.append((cur_dt, "add", s))
        for s in sorted(prev_syms - cur_syms):
            events.append((cur_dt, "remove", s))
    return events


def build_intervals(current, events):
    """Reconstruct [(symbol, added, removed_or_None)] intervals + dangling count.

    Identical sweep semantics to membership_history.build_intervals():
    - Removes close an open interval (opening at FLOOR if pre-history).
    - Current members keep one open interval (removed=None).
    - Non-current dangling adds are dropped and counted.
    """
    by_sym = {}
    for d, action, sym in events:
        by_sym.setdefault(sym, []).append((d, action))

    intervals, dangling = [], 0
    for sym in sorted(set(current) | set(by_sym)):
        evs = sorted(by_sym.get(sym, ()), key=lambda x: (x[0], 0 if x[1] == "remove" else 1))
        stints, open_at, last_closed = [], None, None
        for d, action in evs:
            if action == "add":
                if open_at is None:
                    open_at = d
            else:
                if open_at is not None:
                    stints.append((open_at, d))
                else:
                    start = (last_closed + timedelta(days=1)) if last_closed else FLOOR
                    stints.append((start, d))
                open_at, last_closed = None, d
        if sym in current:
            if open_at is None:
                start = (last_closed + timedelta(days=1)) if last_closed else current[sym]
                open_at = start
            stints.append((open_at, None))
        elif open_at is not None:
            dangling += 1
        for a, r in stints:
            intervals.append((sym, a, r))
    return intervals, dangling


def fetch_current():
    r = requests.get(NIFTY500_CSV_URL, headers=UA, timeout=30)
    r.raise_for_status()
    return parse_current_csv(r.text)


def load_circular_dir(path):
    events = []
    p = Path(path)
    for f in sorted(p.iterdir()):
        if not f.is_file():
            continue
        suf = f.suffix.lower()
        if suf == ".csv":
            events.extend(parse_changes_csv(f.read_text(encoding="utf-8", errors="replace")))
        elif suf in (".txt", ".md"):
            events.extend(parse_circular_text(f.read_text(encoding="utf-8", errors="replace")))
        elif suf == ".pdf":
            try:
                from pypdf import PdfReader
                txt = "\n".join(page.extract_text() or "" for page in PdfReader(str(f)).pages)
                events.extend(parse_circular_text(txt))
            except Exception as exc:
                print(f"WARN could not read PDF {f.name}: {exc}", flush=True)
    return events


def write_intervals(conn, intervals):
    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute("DELETE FROM index_membership WHERE universe = %s AND source = %s",
                        (UNIVERSE, SOURCE))
            cur.executemany(
                "INSERT INTO index_membership (universe, symbol, added, removed, source) "
                "VALUES (%s, %s, %s, %s, %s)",
                [(UNIVERSE, s, a, r, SOURCE) for s, a, r in intervals],
            )
    return len(intervals)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--current-csv", help="local ind_nifty500list.csv (default: fetch NSE)")
    ap.add_argument("--changes", help="normalized CSV of NIFTY 500 add/remove events")
    ap.add_argument("--circulars-dir", help="directory of NSE reconstitution .txt/.pdf/.csv files")
    ap.add_argument("--from-snapshots", action="store_true",
                    help="also incorporate weekly universe_membership_snapshots from DB")
    ap.add_argument("--dry-run", action="store_true", help="parse and validate without DB writes")
    args = ap.parse_args(argv)

    current = (parse_current_csv(Path(args.current_csv).read_text(encoding="utf-8"))
               if args.current_csv else fetch_current())
    events = []
    if args.changes:
        events.extend(parse_changes_csv(Path(args.changes).read_text(encoding="utf-8")))
    if args.circulars_dir:
        events.extend(load_circular_dir(args.circulars_dir))

    with job_run("nifty-membership") as run:
        conn = connect()
        try:
            with conn.cursor() as cur:
                if args.from_snapshots:
                    cur.execute(
                        "SELECT snapshot_date, symbol FROM universe_membership_snapshots "
                        "WHERE universe = %s ORDER BY snapshot_date, symbol", (UNIVERSE,))
                    by_dt = {}
                    for dt_v, sym in cur.fetchall():
                        by_dt.setdefault(dt_v, set()).add(sym)
                    events.extend(events_from_snapshots(list(by_dt.items())))
                cur.execute(
                    "SELECT symbol FROM universe_constituents WHERE universe = %s AND active",
                    (UNIVERSE,))
                active = {r[0] for r in cur.fetchall()}

            intervals, dangling = build_intervals(current, events)
            recon_current = {s for s, _a, r in intervals if r is None}
            drift = len(recon_current ^ active) if active else 0
            if active and drift > 25:
                print(f"FAIL drift={drift} vs active {UNIVERSE} ({len(active)}) — refusing to write",
                      flush=True)
                return 1
            if args.dry_run:
                print(f"DRY-RUN intervals={len(intervals)} current={len(recon_current)} "
                      f"events={len(events)} dangling={dangling} drift={drift}", flush=True)
                return 0
            n = write_intervals(conn, intervals)
            run.rows = n
            print(f"NIFTY-MEMBERSHIP-OK intervals={n} current={len(recon_current)} "
                  f"events={len(events)} dangling={dangling} drift={drift}", flush=True)
            return 0
        finally:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
