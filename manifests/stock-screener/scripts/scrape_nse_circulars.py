#!/usr/bin/env python3
"""
Scrape NSE Indices (niftyindices.com) press releases and download NIFTY 500
reconstitution / replacement / exclusion PDFs into <out-dir>/raw/ so that
Step 2 (nifty_membership.py --circulars-dir ...) can run.

Source page: https://www.niftyindices.com/media   (fully server-rendered;
no browser/Playwright required)

What is collected (all dates by default; optionally bounded by CUTOFF / --cutoff):
  * Semi-annual reconstitution releases titled "Replacements in indices"
    (Feb & Aug each year). Each contains Section A.2 NIFTY 500.
    Also matches "Replacement in indices" and
    "Revision in criteria and replacements in indices".
  * Any NIFTY 500-specific ad-hoc release whose title mentions NIFTY 500
    and one of replacement / exclusion / inclusion.

The script is idempotent: already-downloaded files are skipped. It writes a
manifest (<out-dir>/manifest.csv) listing every candidate it found
with a keep/skip reason, so you can verify coverage before running Step 2.

Usage:
  python scrape_nse_circulars.py                       # default out-dir: out/nse-circulars
  python scrape_nse_circulars.py --out-dir /tmp/nse    # custom output dir
  python scrape_nse_circulars.py --cutoff 2026-10-01   # optional exclusive upper date bound
  CUTOFF=2026-10-01 python scrape_nse_circulars.py     # override cutoff via env
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
import time
from datetime import date, datetime
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.niftyindices.com/media"
DEFAULT_OUT_DIR = os.path.join("out", "nse-circulars")

# Optional exclusive upper date bound (YYYY-MM-DD). Unset/None collects all
# circulars through today so the weekly CronJob picks up new reconstitutions.
_ENV_CUTOFF = (os.environ.get("CUTOFF") or "").strip()
CUTOFF = date.fromisoformat(_ENV_CUTOFF) if _ENV_CUTOFF else None
_UNSET = object()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
PAGE_TIMEOUT = 120   # /media is ~950 KB; allow generous read time
DL_TIMEOUT = 60
MAX_PAGE_RETRIES = 15
PAGE_RETRY_SLEEP = 8  # seconds between page-fetch retries (be gentle / avoid rate limits)

# Generic semi-annual reconstitution release (covers ALL indices incl NIFTY 500,
# Section A.2). Examples:
#   "Replacements in indices w.e.f. December 31, 2026"
#   "Replacement in indices w.e.f. November 30, 2026"
#   "Revision in criteria and replacements in indices"
GENERIC_RECON = re.compile(
    r"replac(?:ement)?s?\s+in\s+indices\b"
    r"|replac(?:ement)?\s+in\s+indices\b"
    r"|revision\s+in\s+criteria\s+and\s+replacements\s+in\s+indices",
    re.IGNORECASE,
)

# NIFTY 500-specific ad-hoc release (replacement / exclusion / inclusion),
# matching either word order (e.g. "Replacement in Nifty 500" or "Nifty 500 exclusion").
NIFTY500_SPECIFIC = re.compile(
    r"(?:nifty\s*500.{0,80}?(?:replac|exclusion|inclusion)"
    r"|(?:replac|exclusion|inclusion).{0,80}?nifty\s*500)",
    re.IGNORECASE | re.DOTALL,
)


def parse_entries(html: str):
    """Return list of (date, pdf_url, title) tuples from the /media page."""
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    seen = set()
    for li in soup.find_all("li"):
        a = li.find("a", href=True)
        span = li.find("span")
        if not a:
            continue
        href = a["href"].strip()
        if "/Press_Release/" not in href or not href.lower().endswith(".pdf"):
            continue
        title = a.get_text(" ", strip=True)
        datestr = span.get_text(" ", strip=True) if span else ""
        key = (datestr, href, title)
        if key in seen:
            continue
        seen.add(key)
        entries.append((datestr, href, title))
    return entries


def parse_date(datestr: str):
    """Parse 'December 24, 2026' -> date, or None if unparseable."""
    if not datestr:
        return None
    try:
        return datetime.strptime(datestr.strip(), "%B %d, %Y").date()
    except ValueError:
        return None


def should_keep(datestr: str, title: str, cutoff=_UNSET):
    """Return (keep: bool, reason: str) for a candidate entry."""
    bound = CUTOFF if cutoff is _UNSET else cutoff
    d = parse_date(datestr)
    if d is None:
        return False, "unparseable-date"
    if bound is not None and d >= bound:
        return False, f"on-or-after-{bound.isoformat()}"
    if GENERIC_RECON.search(title):
        return True, "generic-reconstitution"
    if NIFTY500_SPECIFIC.search(title):
        return True, "nifty500-specific"
    return False, "not-nifty500-relevant"


def download(pdf_url: str, dest: str) -> bool:
    """Download one PDF; return True on success. Skip if dest already exists."""
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        print(f"  skip (exists): {os.path.basename(dest)}")
        return True
    try:
        r = requests.get(pdf_url, headers=HEADERS, timeout=DL_TIMEOUT)
        r.raise_for_status()
        ct = r.headers.get("Content-Type", "")
        if "pdf" not in ct.lower() and not r.content.startswith(b"%PDF"):
            print(f"  skip (not PDF, ct={ct}): {pdf_url}")
            return False
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:
            f.write(r.content)
        print(f"  downloaded ({len(r.content)} bytes): {os.path.basename(dest)}")
        return True
    except Exception as e:
        print(f"  ERROR downloading {pdf_url}: {e}")
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--out-dir",
        default=DEFAULT_OUT_DIR,
        help=f"output directory root (default: {DEFAULT_OUT_DIR}); "
             "PDFs go into <out-dir>/raw/, manifest into <out-dir>/",
    )
    ap.add_argument(
        "--cutoff",
        default=None,
        help="optional exclusive upper date bound YYYY-MM-DD (default: CUTOFF env or none)",
    )
    args = ap.parse_args(argv)
    cutoff = date.fromisoformat(args.cutoff) if args.cutoff else CUTOFF

    out_dir = args.out_dir
    raw_dir = os.path.join(out_dir, "raw")
    manifest_path = os.path.join(out_dir, "manifest.csv")
    os.makedirs(raw_dir, exist_ok=True)

    print(f"Fetching {BASE_URL} ...")
    last_err = None
    html = None
    for attempt in range(1, MAX_PAGE_RETRIES + 1):
        try:
            r = requests.get(BASE_URL, headers=HEADERS, timeout=(20, PAGE_TIMEOUT))
            r.raise_for_status()
            html = r.text
            break
        except Exception as e:
            last_err = e
            print(f"  page fetch attempt {attempt} failed: {e}; retrying in {PAGE_RETRY_SLEEP}s...")
            html = None
            time.sleep(PAGE_RETRY_SLEEP)
    if html is None:
        print(f"  GIVE UP fetching {BASE_URL}: {last_err}")
        return 1
    entries = parse_entries(html)
    print(f"Found {len(entries)} press-release PDF entries on /media.")

    kept, total_dl = 0, 0
    manifest_rows = []

    for datestr, href, title in entries:
        pdf_url = urljoin("https://www.niftyindices.com", href)
        fname = os.path.basename(href).replace(" ", "_") or "circular.pdf"
        dest = os.path.join(raw_dir, fname)

        keep, reason = should_keep(datestr, title, cutoff=cutoff)
        manifest_rows.append(
            {
                "date": datestr,
                "pdf_url": pdf_url,
                "title": title,
                "keep": "YES" if keep else "no",
                "reason": reason,
                "dest": dest,
            }
        )

        if not keep:
            continue

        kept += 1
        marker = "KEEP"
        print(f"[{marker}] {datestr} | {title} | {pdf_url}")
        if download(pdf_url, dest):
            total_dl += 1

    # Write manifest for auditability.
    manifest_rows.sort(key=lambda row: row["date"] or "")
    with open(manifest_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f, fieldnames=["date", "keep", "reason", "title", "pdf_url", "dest"]
        )
        w.writeheader()
        w.writerows(manifest_rows)

    window_lbl = f"< {cutoff.isoformat()}" if cutoff is not None else "all dates"
    print("\n--- Summary ---")
    print(f"Total entries on /media : {len(entries)}")
    print(f"Kept ({window_lbl}, NIFTY 500 relevant): {kept}")
    print(f"PDFs downloaded/fresh in {raw_dir}: {total_dl}")
    print(f"Manifest written to: {manifest_path}")
    print(f"\nNext:  nifty_membership.py --circulars-dir {raw_dir} --from-snapshots")
    return 0


if __name__ == "__main__":
    sys.exit(main())
