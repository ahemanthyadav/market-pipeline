"""Unit tests for scrape_nse_circulars.py (no network).

    python3 tests/test_scrape_nse_circulars.py
"""
import csv
import importlib.util
import io
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

try:
    import bs4  # noqa: F401
except ImportError as exc:
    print(f"SKIP: {exc}")
    raise SystemExit(0)

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "manifests/stock-screener/scripts/scrape_nse_circulars.py"

spec = importlib.util.spec_from_file_location("scrape_nse_circulars", SCRIPT)
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


SAMPLE_HTML = """
<ul>
  <li><span>December 24, 2026</span><a href="/Press_Release/ind_prs24122026.pdf">Replacements in indices w.e.f. December 31, 2026</a></li>
  <li><span>December 24, 2026</span><a href="/Press_Release/ind_prs24122026.pdf">Replacements in indices w.e.f. December 31, 2026</a></li>
  <li><span>August 20, 2026</span><a href="/Press_Release/ind_prs20082026.pdf">Replacement in Nifty 500 w.e.f. August 28, 2026</a></li>
  <li><span>June 10, 2026</span><a href="/Press_Release/ind_prs10062026.pdf">Launch of Nifty Fixed Income Index</a></li>
  <li><span>May 01, 2026</span><a href="/other/ignore.pdf">Replacements in indices</a></li>
  <li><span>May 01, 2026</span><a href="/Press_Release/ignore.html">Replacements in indices</a></li>
</ul>
"""


class ScrapeNseCircularsTest(unittest.TestCase):
    def test_parse_date_uses_datetime_strptime(self):
        self.assertEqual(sc.parse_date("December 24, 2026"), date(2026, 12, 24))
        self.assertEqual(sc.parse_date("  March 05, 2025  "), date(2025, 3, 5))
        self.assertIsNone(sc.parse_date(""))
        self.assertIsNone(sc.parse_date("2026-12-24"))

    def test_parse_entries_filters_and_deduplicates(self):
        entries = sc.parse_entries(SAMPLE_HTML)
        self.assertEqual(len(entries), 3)
        self.assertEqual(
            entries[0],
            (
                "December 24, 2026",
                "/Press_Release/ind_prs24122026.pdf",
                "Replacements in indices w.e.f. December 31, 2026",
            ),
        )

    def test_should_keep_default_has_no_cutoff(self):
        self.assertIsNone(sc.CUTOFF)
        self.assertEqual(
            sc.should_keep("December 24, 2026", "Replacements in indices w.e.f. December 31, 2026"),
            (True, "generic-reconstitution"),
        )
        self.assertEqual(
            sc.should_keep("August 20, 2026", "Exclusion from Nifty 500 w.e.f. August 28, 2026"),
            (True, "nifty500-specific"),
        )
        self.assertEqual(
            sc.should_keep("June 10, 2026", "Launch of Nifty Fixed Income Index"),
            (False, "not-nifty500-relevant"),
        )
        self.assertEqual(
            sc.should_keep("bad-date", "Replacements in indices"),
            (False, "unparseable-date"),
        )

    def test_should_keep_honors_explicit_cutoff(self):
        c = date(2026, 10, 1)
        self.assertEqual(
            sc.should_keep("December 24, 2026", "Replacements in indices", cutoff=c),
            (False, "on-or-after-2026-10-01"),
        )
        self.assertEqual(
            sc.should_keep("October 01, 2026", "Replacements in indices", cutoff=c),
            (False, "on-or-after-2026-10-01"),
        )
        self.assertEqual(
            sc.should_keep("September 30, 2026", "Replacements in indices", cutoff=c),
            (True, "generic-reconstitution"),
        )

    def test_download_writes_pdf_skips_existing_and_rejects_html(self):
        with tempfile.TemporaryDirectory() as td:
            pdf_dest = Path(td) / "a.pdf"
            bad_dest = Path(td) / "b.pdf"

            def fake_get(url, headers=None, timeout=None):
                if "bad" in url:
                    return types.SimpleNamespace(
                        raise_for_status=lambda: None,
                        headers={"Content-Type": "text/html"},
                        content=b"<html>nope</html>",
                    )
                return types.SimpleNamespace(
                    raise_for_status=lambda: None,
                    headers={"Content-Type": "application/pdf"},
                    content=b"%PDF-1.4\nbody",
                )

            with patch.object(sc.requests, "get", side_effect=fake_get) as mget:
                with redirect_stdout(io.StringIO()):
                    self.assertTrue(sc.download("https://example.test/good.pdf", str(pdf_dest)))
                    self.assertEqual(pdf_dest.read_bytes(), b"%PDF-1.4\nbody")
                    # Second call skips existing non-empty file without hitting requests.get
                    self.assertTrue(sc.download("https://example.test/good.pdf", str(pdf_dest)))
                    self.assertEqual(mget.call_count, 1)
                    # Non-PDF response is rejected and not written
                    self.assertFalse(sc.download("https://example.test/bad.pdf", str(bad_dest)))
                    self.assertFalse(bad_dest.exists())

    def test_main_end_to_end_and_cutoff_flag(self):
        with tempfile.TemporaryDirectory() as td:
            def fake_get(url, headers=None, timeout=None):
                if url == sc.BASE_URL:
                    return types.SimpleNamespace(raise_for_status=lambda: None, text=SAMPLE_HTML)
                return types.SimpleNamespace(
                    raise_for_status=lambda: None,
                    headers={"Content-Type": "application/pdf"},
                    content=b"%PDF-1.4\nfake",
                )

            with patch.object(sc.requests, "get", side_effect=fake_get):
                out_all = Path(td) / "all"
                with redirect_stdout(io.StringIO()):
                    rc = sc.main(["--out-dir", str(out_all)])
                self.assertEqual(rc, 0)
                self.assertEqual(
                    sorted(p.name for p in (out_all / "raw").glob("*.pdf")),
                    ["ind_prs20082026.pdf", "ind_prs24122026.pdf"],
                )
                with open(out_all / "manifest.csv", newline="", encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 3)
                self.assertEqual(sum(1 for r in rows if r["keep"] == "YES"), 2)

                out_cut = Path(td) / "cut"
                with redirect_stdout(io.StringIO()):
                    rc2 = sc.main(["--out-dir", str(out_cut), "--cutoff", "2026-10-01"])
                self.assertEqual(rc2, 0)
                self.assertEqual(
                    sorted(p.name for p in (out_cut / "raw").glob("*.pdf")),
                    ["ind_prs20082026.pdf"],
                )


if __name__ == "__main__":
    unittest.main()
