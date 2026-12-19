"""Live US market data via the OpenBB SDK (delayed Nasdaq quotes).

/openbb price <symbol>   — delayed price: last, change %, day range, 52w, cap
/openbb quote <symbol>   — full delayed quote (price + day/52w/cap/dividend)
/openbb news <symbol>    — recent company news headlines
/openbb profile <symbol> — company profile: sector, industry, description, employees

OpenBB is imported lazily: /openbb is unavailable (with a clear message) if the
SDK is not installed in the image. Quotes/news are live/delayed from Nasdaq —
never from TimescaleDB — so this command opens no DB connection. A symbol the
user types as a name ("apple") is resolved by bot.py's symbol_lookup, which reads
the live TimescaleDB universe; Indian symbols (.NS/.BO) fall back to /stock.
"""

import html

import stocks

_SCREEN_LIMIT = 10


def _router():
    """Build OpenBB equity + news routers, or None if the SDK is absent."""
    try:
        from openbb_core.app.command_runner import CommandRunner
        from openbb.package.nasdaq_equity import ROUTER_nasdaq_equity
        from openbb.package.news import ROUTER_news
        cr = CommandRunner()
        return ROUTER_nasdaq_equity(command_runner=cr), ROUTER_news(
            command_runner=cr)
    except Exception as exc:  # noqa: BLE001 — SDK missing, no network, bad settings
        print(f"WARN openbb unavailable: {exc.__class__.__name__}", flush=True)
        return None


def _unavailable() -> str:
    return ("Live market data is unavailable — the OpenBB SDK is not installed in "
            "this image (add `openbb` to requirements.lock and run the §6 image "
            "cycle).")


def usage() -> str:
    return (
        "<b>/openbb</b> — live US market data via the OpenBB SDK (delayed Nasdaq "
        "quotes/news, never TimescaleDB):\n"
        "<code>/openbb price <i>symbol</i></code> — delayed price: last, change %, "
        "day range, 52-week high/low, market cap\n"
        "<code>/openbb quote <i>symbol</i></code> — full delayed quote: bid/ask, "
        "open/high/low/close, volume, dividend yield\n"
        "<code>/openbb news <i>symbol</i></code> — recent company news headlines\n"
        "<code>/openbb profile <i>symbol</i></code> — company profile: sector, "
        "industry, description, employees, website\n"
        "Type a name (<code>/openbb price apple</code>) — it is resolved to a US "
        "ticker through the live TimescaleDB universe. Indian symbols (.NS/.BO) use "
        "<code>/stock</code> instead."
    )


def _quote_row(symbol: str):
    """Fetch one delayed quote; returns (record, error_msg)."""
    routers = _router()
    if routers is None:
        return None, _unavailable()
    eq_router, _news_router = routers
    try:
        result = eq_router.quote(symbol=symbol.upper())
    except Exception as exc:  # noqa: BLE001 — one bad symbol must not kill the bot
        return None, f"OpenBB quote failed for <b>{html.escape(symbol)}</b> " \
                     f"({exc.__class__.__name__})."
    if not result.results:
        return None, f"No quote for <b>{html.escape(symbol)}</b>."
    return result.results[0], None


def price(symbol: str) -> str:
    q, err = _quote_row(symbol)
    if err:
        return err
    change = q.change if q.change is not None else None
    pct = q.change_percent if q.change_percent is not None else None
    if pct is None and change is not None and q.prev_close:
        pct = change / q.prev_close
    return (
        f"<b>{html.escape(str(q.symbol))}</b> — {html.escape(str(q.name or symbol))}\n"
        f"exchange {html.escape(str(q.exchange or 'n/a'))} · "
        f"sector {html.escape(str(q.sector or 'n/a'))}\n"
        f"last {stocks.px(q.last_price)} · change {stocks.px(change) if change is not None else 'n/a'} "
        f"({stocks.pct(pct) if pct is not None else 'n/a'})\n"
        f"prev close {stocks.px(q.prev_close)} · day "
        f"{stocks.px(q.open)}/{stocks.px(q.high)}/{stocks.px(q.low)}\n"
        f"52w {stocks.px(q.year_low)}–{stocks.px(q.year_high)} · "
        f"market cap {stocks.big(q.market_cap)}"
    )


def quote(symbol: str) -> str:
    q, err = _quote_row(symbol)
    if err:
        return err
    pct = q.change_percent if q.change_percent is not None else None
    if pct is None and q.change is not None and q.prev_close:
        pct = q.change / q.prev_close
    return (
        f"<b>{html.escape(str(q.symbol))}</b> — {html.escape(str(q.name or symbol))}\n"
        f"exchange {html.escape(str(q.exchange or 'n/a'))} · "
        f"sector {html.escape(str(q.sector or 'n/a'))} · "
        f"industry {html.escape(str(q.industry or 'n/a'))}\n"
        f"bid {stocks.px(q.bid)} / ask {stocks.px(q.ask)} · last "
        f"{stocks.px(q.last_price)} · change {stocks.px(q.change) if q.change is not None else 'n/a'} "
        f"({stocks.pct(pct) if pct is not None else 'n/a'})\n"
        f"open {stocks.px(q.open)} · high {stocks.px(q.high)} · low "
        f"{stocks.px(q.low)} · prev close {stocks.px(q.prev_close)}\n"
        f"volume {stocks.num(q.volume) if q.volume is not None else 'n/a'} · "
        f"52w {stocks.px(q.year_low)}–{stocks.px(q.year_high)} · "
        f"market cap {stocks.big(q.market_cap)} · "
        f"div yield {stocks.pct(q.dividend_yield, 2) if q.dividend_yield is not None else 'n/a'}"
    )


def news(symbol: str) -> str:
    routers = _router()
    if routers is None:
        return _unavailable()
    _eq_router, news_router = routers
    try:
        result = news_router.company(symbol=symbol.upper(), limit=5)
    except Exception as exc:  # noqa: BLE001
        return f"OpenBB news failed for <b>{html.escape(symbol)}</b> " \
               f"({exc.__class__.__name__})."
    if not result.results:
        return f"No news for <b>{html.escape(symbol)}</b>."
    lines = [f"<b>{html.escape(str(symbol))}</b> — recent company news:"]
    for item in result.results:
        title = str(getattr(item, "title", "") or "").strip()
        date = getattr(item, "date", None)
        when = f"{date:%d %b} · " if date else ""
        if title:
            lines.append(f"• {when}{html.escape(title)}")
    return "\n".join(lines)


def profile(symbol: str) -> str:
    routers = _router()
    if routers is None:
        return _unavailable()
    eq_router, _news_router = routers
    try:
        result = eq_router.profile(symbol=symbol.upper())
    except Exception as exc:  # noqa: BLE001
        return f"OpenBB profile failed for <b>{html.escape(symbol)}</b> " \
               f"({exc.__class__.__name__})."
    if not result.results:
        return f"No profile for <b>{html.escape(symbol)}</b>."
    p = result.results[0]
    industry = (getattr(p, "industry_group", None)
                or getattr(p, "industry_category", None)
                or "n/a")
    desc = str(p.long_description or p.short_description or "")
    lines = [
        f"<b>{html.escape(str(p.symbol))}</b> — {html.escape(str(p.name or symbol))}",
        f"exchange {html.escape(str(p.exchange or 'n/a'))} · "
        f"sector {html.escape(str(p.sector or 'n/a'))} · "
        f"industry {html.escape(str(industry))}",
        f"employees {stocks.num(p.employees, 0)} · website "
        f"{html.escape(str(p.company_url or 'n/a'))}",
    ]
    if desc:
        lines.append(f"about: {html.escape(desc)[:500]}")
    return "\n".join(lines)
