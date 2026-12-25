"""Live US market data via the cluster OpenBB Platform API (on minipc).

/openbb price <symbol>   — delayed price: last, change %, day range, 52w, cap
/openbb quote <symbol>   — full delayed quote (price + day/52w/cap/dividend)
/openbb news <symbol>    — recent company news headlines
/openbb profile <symbol> — company profile: sector, industry, description

Calls the cluster-internal `openbb-api` service (default
http://openbb-api.market-data.svc.cluster.local:6900, overridable via
OPENBB_API_URL) over plain HTTP so telegram-bot on 1 GB pi1 never has to import
the ~850 MB OpenBB Python SDK in-process.
"""

from datetime import date, datetime
import html
import os

import requests

import stocks

DEFAULT_API_URL = "http://openbb-api.market-data.svc.cluster.local:6900"
TIMEOUT_S = 20


def _api_base() -> str:
    return (os.environ.get("OPENBB_API_URL") or DEFAULT_API_URL).rstrip("/")


def _get_results(path: str, params: dict) -> tuple[list | None, str | None]:
    """GET an OpenBB REST endpoint; returns (results_list, error_class_name)."""
    url = f"{_api_base()}{path}"
    try:
        r = requests.get(url, params=params, timeout=TIMEOUT_S)
        r.raise_for_status()
        payload = r.json()
    except Exception as exc:  # noqa: BLE001 — one bad call must not kill the bot
        return None, exc.__class__.__name__
    results = payload.get("results") if isinstance(payload, dict) else None
    return (results if isinstance(results, list) else []), None


def _fmt_date(raw) -> str:
    if raw is None:
        return ""
    if isinstance(raw, (datetime, date)):
        return f"{raw:%d %b} · "
    s = str(raw).strip()
    if len(s) >= 10:
        try:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
            return f"{dt:%d %b} · "
        except ValueError:
            pass
    return ""


def usage() -> str:
    return (
        "<b>/openbb</b> — live US market data via OpenBB API (delayed Nasdaq "
        "quotes/news, never TimescaleDB):\n"
        "<code>/openbb price <i>symbol</i></code> — delayed price: last, change %, "
        "day range, 52-week high/low, market cap\n"
        "<code>/openbb quote <i>symbol</i></code> — full delayed quote: bid/ask, "
        "open/high/low/close, volume, dividend yield\n"
        "<code>/openbb news <i>symbol</i></code> — recent company news headlines\n"
        "<code>/openbb profile <i>symbol</i></code> — company profile: sector, "
        "industry, description\n"
        "Type a name (<code>/openbb price apple</code>) — it is resolved to a US "
        "ticker through the live TimescaleDB universe. Indian symbols (.NS/.BO) use "
        "<code>/stock</code> instead."
    )


def _quote_row(symbol: str):
    """Fetch one delayed quote; returns (record_dict, error_msg)."""
    results, err = _get_results("/api/v1/nasdaq/equity/quote", {"symbol": symbol.upper()})
    if err:
        return None, f"OpenBB quote failed for <b>{html.escape(symbol)}</b> ({err})."
    if not results:
        return None, f"No quote for <b>{html.escape(symbol)}</b>."
    return results[0], None


def price(symbol: str) -> str:
    q, err = _quote_row(symbol)
    if err:
        return err
    change = q.get("change")
    pct = q.get("change_percent")
    prev_close = q.get("prev_close")
    if pct is None and change is not None and prev_close:
        pct = change / prev_close
    return (
        f"<b>{html.escape(str(q.get('symbol') or symbol.upper()))}</b> — "
        f"{html.escape(str(q.get('name') or symbol))[:16]}\n"
        f"last {stocks.px(q.get('last_price'))} · change "
        f"{stocks.px(change) if change is not None else 'n/a'} "
        f"({stocks.pct(pct) if pct is not None else 'n/a'})\n"
        f"52w {stocks.px(q.get('year_low'))}–{stocks.px(q.get('year_high'))} · "
        f"market cap {stocks.big(q.get('market_cap'))}"
    )


def quote(symbol: str) -> str:
    q, err = _quote_row(symbol)
    if err:
        return err
    change = q.get("change")
    pct = q.get("change_percent")
    prev_close = q.get("prev_close")
    if pct is None and change is not None and prev_close:
        pct = change / prev_close
    vol = q.get("volume")
    div_y = q.get("dividend_yield")
    return (
        f"<b>{html.escape(str(q.get('symbol') or symbol.upper()))}</b> — "
        f"{html.escape(str(q.get('name') or symbol))}\n"
        f"exchange {html.escape(str(q.get('exchange') or 'n/a'))} · "
        f"sector {html.escape(str(q.get('sector') or 'n/a'))} · "
        f"industry {html.escape(str(q.get('industry') or 'n/a'))}\n"
        f"bid {stocks.px(q.get('bid'))} / ask {stocks.px(q.get('ask'))} · last "
        f"{stocks.px(q.get('last_price'))} · change "
        f"{stocks.px(change) if change is not None else 'n/a'} "
        f"({stocks.pct(pct) if pct is not None else 'n/a'})\n"
        f"open {stocks.px(q.get('open'))} · high {stocks.px(q.get('high'))} · low "
        f"{stocks.px(q.get('low'))} · prev close {stocks.px(prev_close)}\n"
        f"volume {stocks.num(vol) if vol is not None else 'n/a'} · "
        f"52w {stocks.px(q.get('year_low'))}–{stocks.px(q.get('year_high'))} · "
        f"market cap {stocks.big(q.get('market_cap'))} · "
        f"div yield {stocks.pct(div_y, 2) if div_y is not None else 'n/a'}"
    )


def news(symbol: str) -> str:
    results, err = _get_results(
        "/api/v1/news/company",
        {"provider": "nasdaq", "symbol": symbol.upper(), "limit": 5},
    )
    if err:
        return f"OpenBB news failed for <b>{html.escape(symbol)}</b> ({err})."
    if not results:
        return f"No news for <b>{html.escape(symbol)}</b>."
    lines = [f"<b>{html.escape(str(symbol.upper()))}</b> — recent company news:"]
    for item in results:
        title = str((item or {}).get("title") or "").strip()
        when = _fmt_date((item or {}).get("date"))
        if title:
            lines.append(f"• {when}{html.escape(title)}")
    return "\n".join(lines)


def profile(symbol: str) -> str:
    results, err = _get_results("/api/v1/nasdaq/equity/profile", {"symbol": symbol.upper()})
    if err:
        return f"OpenBB profile failed for <b>{html.escape(symbol)}</b> ({err})."
    if not results:
        return f"No profile for <b>{html.escape(symbol)}</b>."
    p = results[0]
    industry = (
        p.get("industry")
        or p.get("industry_group")
        or p.get("industry_category")
        or "n/a"
    )
    desc = str(p.get("long_description") or p.get("short_description") or "")
    lines = [
        f"<b>{html.escape(str(p.get('symbol') or symbol.upper()))}</b> — "
        f"{html.escape(str(p.get('name') or symbol))}",
        f"exchange {html.escape(str(p.get('exchange') or 'n/a'))} · "
        f"sector {html.escape(str(p.get('sector') or 'n/a'))} · "
        f"industry {html.escape(str(industry))}",
    ]
    emp = p.get("employees")
    web = p.get("company_url")
    if emp is not None or web:
        lines.append(
            f"employees {stocks.num(emp, 0) if emp is not None else 'n/a'} · "
            f"website {html.escape(str(web or 'n/a'))}"
        )
    if desc:
        lines.append(f"about: {html.escape(desc)[:500]}")
    return "\n".join(lines)
