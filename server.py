"""
Gold & Crypto Trading Signal Web Dashboard Server (aiohttp).
Serves live Binance, Bybit, Gold Fiat (GC=F), Macro (DXY, US10Y), Public News Sentiment,
automatic Resistance/Support detection, Projected Highs, and Custom Entry SL/TP Calculator.
"""

import asyncio
import datetime
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from aiohttp import web
import aiohttp

from backend.market_data import (
    fetch_binance_candles,
    fetch_bybit_candles,
    fetch_crypto_fear_greed,
    fetch_exchange_tickers,
    fetch_live_spot_gold,
    fetch_macro_snapshot,
    fetch_order_book_and_order_flow,
    fetch_spot_xau_candles,
    fetch_yahoo_candles,
)
from backend.news_engine import fetch_asset_news
from backend.analysis import analyze_market, evaluate_custom_entry

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"

# Simple in-memory TTL cache to keep UI instant and avoid rate limits
_CACHE: Dict[str, Tuple[float, Any]] = {}


def cache_get(key: str, ttl: float) -> Any:
    item = _CACHE.get(key)
    if not item:
        return None
    ts, val = item
    if time.time() - ts > ttl:
        return None
    return val


def cache_set(key: str, val: Any) -> None:
    _CACHE[key] = (time.time(), val)


def _resolve_symbol_for_exchange(asset: str, exchange: str) -> str:
    a = asset.upper().strip()
    if a in ("GOLD", "XAUUSD", "GC=F"):
        if exchange == "spot_xau":
            return "XAU/USD"
        if exchange == "gold_fiat":
            return "GC=F"
        if exchange == "bybit_xaut":
            return "XAUTUSDT"
        return "PAXGUSDT"
    if exchange == "gold_fiat":
        return "GC=F"
    if not a.endswith("USDT") and not a.endswith("USD"):
        return f"{a}USDT"
    return a


async def build_dashboard_payload(
    session: aiohttp.ClientSession,
    asset: str = "GOLD",
    exchange: str = "spot_xau",
    market: str = "futures",
    timeframe: str = "15m",
    mode: str = "intraday",
    force: bool = False,
    daily_cap: int = 7,
) -> Dict[str, Any]:
    asset = asset.upper().strip() or "GOLD"
    exchange = exchange.lower().strip() or ("spot_xau" if asset == "GOLD" else "binance")
    if asset != "GOLD" and exchange in ("spot_xau", "gold_fiat", "bybit_xaut"):
        exchange = "binance"
    market = market.lower().strip() or "futures"
    mode = "swing" if str(mode).lower().strip() == "swing" else "intraday"
    timeframe = timeframe.lower().strip() or ("15m" if mode == "intraday" else "4h")
    daily_cap = daily_cap if daily_cap in (5, 7, 10) else 7

    cache_key = f"dash:{asset}:{exchange}:{market}:{timeframe}:{mode}:cap{daily_cap}"
    if not force:
        cached = cache_get(cache_key, ttl=15.0 if mode == "intraday" else 20.0)
        if cached:
            return cached

    ex_symbol = _resolve_symbol_for_exchange(asset, exchange)
    is_gold_req = asset in ("GOLD", "XAUUSD", "PAXGUSDT", "XAUTUSDT", "GC=F")

    # Fetch macro (cached 60s, Gold only!) and news (cached 180s)
    macro_key = "macro:global"
    news_key = f"news:{'GOLD' if is_gold_req else asset}"

    macro_cached = None if force else cache_get(macro_key, ttl=60.0)
    news_cached = None if force else cache_get(news_key, ttl=180.0)

    async def get_macro():
        if not is_gold_req:
            return {}
        if macro_cached is not None:
            return macro_cached
        m = await fetch_macro_snapshot(session)
        cache_set(macro_key, m)
        return m

    async def get_news():
        if news_cached is not None:
            return news_cached
        n = await fetch_asset_news(session, asset)
        cache_set(news_key, n)
        return n

    async def get_candles(tf: str, spot_gold_ref: Optional[Dict[str, Any]] = None):
        if exchange == "spot_xau":
            return await fetch_spot_xau_candles(session, tf, spot_gold=spot_gold_ref)
        elif exchange == "gold_fiat":
            res = await fetch_yahoo_candles(session, "GC=F", tf)
            return res.get("candles") or []
        elif exchange in ("bybit", "bybit_xaut"):
            c = await fetch_bybit_candles(session, ex_symbol, tf, market=market, limit=500)
            if not c and market == "spot":
                c = await fetch_bybit_candles(session, ex_symbol, tf, market="futures", limit=500)
            if not c:
                c = await fetch_binance_candles(session, ex_symbol, tf, market="spot", limit=500)
            return c
        else:
            c = await fetch_binance_candles(session, ex_symbol, tf, market=market, limit=500)
            if not c and market == "futures":
                c = await fetch_binance_candles(session, ex_symbol, tf, market="spot", limit=500)
            return c

    spot_gold_live = await fetch_live_spot_gold(session) if exchange == "spot_xau" else None

    # Fetch active timeframe + all MTF trend/signal timeframes (5m, 15m, 30m, 1h, 4h, 1d) in parallel without duplicates
    mtf_needed = ["5m", "15m", "30m", "1h", "4h", "1d"]
    unique_tfs = list(dict.fromkeys([timeframe] + mtf_needed))

    async def get_fng():
        if is_gold_req:
            return {"available": False}
        return await fetch_crypto_fear_greed(session)

    tf_results = await asyncio.gather(
        *[get_candles(tf, spot_gold_live) for tf in unique_tfs],
        fetch_exchange_tickers(session, asset),
        get_macro(),
        get_news(),
        fetch_order_book_and_order_flow(session, asset, exchange, market, spot_gold=spot_gold_live),
        get_fng(),
    )
    tf_map = dict(zip(unique_tfs, tf_results[:len(unique_tfs)]))
    tickers, macro, news, order_flow, crypto_fng = tf_results[len(unique_tfs):]

    candles = tf_map.get(timeframe) or []
    anchor_1h_candles = tf_map.get("1h") or candles
    daily_candles = tf_map.get("1d") or candles
    mtf_candles = {tf: (tf_map.get(tf) or []) for tf in mtf_needed}

    if spot_gold_live and spot_gold_live.get("available"):
        macro = dict(macro, spot_gold=spot_gold_live)

    analysis = analyze_market(
        symbol=asset,
        exchange=exchange,
        market=market,
        timeframe=timeframe,
        mode=mode,
        candles=candles,
        anchor_1h_candles=anchor_1h_candles,
        daily_candles=daily_candles,
        tickers=tickers,
        macro=macro,
        news=news,
        mtf_candles=mtf_candles,
        order_flow=order_flow,
        crypto_fng=crypto_fng,
        daily_cap=daily_cap,
    )

    # Strip bulky raw daily candles from macro response
    macro_clean = {k: v for k, v in macro.items() if k != "gold_fiat_daily_candles"}

    payload = {
        "status": "ok",
        "updated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "query": {
            "asset": asset,
            "exchange": exchange,
            "exchange_symbol": ex_symbol,
            "market": market,
            "timeframe": timeframe,
            "mode": mode,
        },
        "tickers": tickers,
        "macro": macro_clean,
        "news": news,
        "analysis": analysis,
    }
    cache_set(cache_key, payload)
    return payload


async def handle_index(request: web.Request) -> web.StreamResponse:
    return web.FileResponse(FRONTEND_DIR / "index.html")


async def handle_dashboard(request: web.Request) -> web.Response:
    q = request.rel_url.query
    asset = q.get("asset", "GOLD")
    exchange = q.get("exchange", "spot_xau" if asset.upper() == "GOLD" else "binance")
    market = q.get("market", "futures")
    mode = q.get("mode", "intraday")
    default_tf = "15m" if mode.lower() != "swing" else "4h"
    timeframe = q.get("timeframe", default_tf)
    force = q.get("force", "0") == "1"

    session: aiohttp.ClientSession = request.app["http_session"]
    payload = await build_dashboard_payload(
        session=session,
        asset=asset,
        exchange=exchange,
        market=market,
        timeframe=timeframe,
        mode=mode,
        force=force,
    )
    return web.json_response(payload)


async def handle_evaluate_entry(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "Invalid JSON body."}, status=400)

    asset = str(body.get("asset", "GOLD"))
    exchange = str(body.get("exchange", "spot_xau" if asset.upper() == "GOLD" else "binance"))
    market = str(body.get("market", "futures"))
    mode = str(body.get("mode", "intraday"))
    timeframe = str(body.get("timeframe", "15m" if mode.lower() != "swing" else "4h"))
    side = str(body.get("side", "SELL")).upper()

    try:
        entry_price = float(body.get("entry_price", 0))
        account_size = float(body.get("account_size", 1000))
        risk_pct = float(body.get("risk_pct", 1.5))
        leverage = float(body.get("leverage", 5))
    except (TypeError, ValueError):
        return web.json_response({"error": "Numeric fields must be valid numbers."}, status=400)

    session: aiohttp.ClientSession = request.app["http_session"]
    payload = await build_dashboard_payload(session, asset, exchange, market, timeframe, mode=mode)
    analysis = payload.get("analysis") or {}
    if "error" in analysis:
        return web.json_response({"error": analysis["error"]}, status=400)

    result = evaluate_custom_entry(
        analysis=analysis,
        side=side,
        entry_price=entry_price,
        market=market,
        account_size=max(10.0, account_size),
        risk_pct=max(0.1, min(25.0, risk_pct)),
        leverage=max(1.0, min(100.0, leverage)),
    )
    return web.json_response({"status": "ok", "evaluation": result})


async def handle_live_price(request: web.Request) -> web.Response:
    """
    Ultra-fast live price tick endpoint (2s TTL) for Spot Gold (XAU/USD),
    Binance (PAXGUSDT or active coin), and Bybit (PAXGUSDT / XAUTUSDT or active coin).
    """
    asset = request.rel_url.query.get("asset", "GOLD").upper().strip() or "GOLD"
    cache_key = f"live:{asset}"
    cached = cache_get(cache_key, ttl=2.0)
    if cached:
        return web.json_response(cached)

    session: aiohttp.ClientSession = request.app["http_session"]
    spot_gold, tickers = await asyncio.gather(
        fetch_live_spot_gold(session),
        fetch_exchange_tickers(session, asset),
    )

    payload = {
        "status": "ok",
        "asset": asset,
        "server_time_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M:%S UTC"),
        "spot_gold": spot_gold,
        "tickers": tickers,
    }
    cache_set(cache_key, payload)
    return web.json_response(payload)


async def handle_watchlist_prices(request: web.Request) -> web.Response:
    """
    Fast multi-coin live price snapshot for background TP/SL Alert Monitor.
    Example: /api/watchlist-prices?symbols=GOLD,BTCUSDT,ETHUSDT,SOLUSDT
    """
    raw_syms = request.rel_url.query.get("symbols", "GOLD,BTCUSDT")
    symbols = [s.strip().upper() for s in raw_syms.split(",") if s.strip()]
    symbols = list(dict.fromkeys(symbols))[:15]
    if not symbols:
        return web.json_response({"status": "ok", "prices": {}})

    cache_key = "wl_prices:" + ",".join(sorted(symbols))
    cached = cache_get(cache_key, ttl=2.0)
    if cached:
        return web.json_response(cached)

    session: aiohttp.ClientSession = request.app["http_session"]

    async def fetch_one(sym: str):
        if sym in ("GOLD", "XAUUSD", "GC=F"):
            sg = await fetch_live_spot_gold(session)
            t = await fetch_exchange_tickers(session, "GOLD")
            paxg = (t.get("binance_futures") or t.get("binance_spot") or {}).get("last")
            spot_p = sg.get("price") if sg.get("available") else paxg
            return sym, {
                "price": spot_p or paxg,
                "spot_gold": spot_p,
                "paxg": paxg,
                "source": "Spot XAU/USD (TradingView Sync)",
            }
        # Standard crypto pair on Binance Futures -> Spot fallback -> Bybit fallback
        norm = sym if (sym.endswith("USDT") or sym.endswith("USD")) else f"{sym}USDT"
        t = await fetch_exchange_tickers(session, norm)
        bf = (t.get("binance_futures") or {}).get("last")
        bs = (t.get("binance_spot") or {}).get("last")
        by = (t.get("bybit_futures") or t.get("bybit_spot") or {}).get("last")
        p = bf or bs or by
        return sym, {
            "price": p,
            "binance_futures": bf,
            "binance_spot": bs,
            "bybit": by,
            "source": "Binance" if (bf or bs) else ("Bybit" if by else "Unavailable"),
        }

    pairs = await asyncio.gather(*[fetch_one(s) for s in symbols])
    prices = {k: v for k, v in pairs}
    payload = {
        "status": "ok",
        "server_time_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M:%S UTC"),
        "prices": prices,
    }
    cache_set(cache_key, payload)
    return web.json_response(payload)


async def handle_health(request: web.Request) -> web.Response:
    return web.json_response({"status": "healthy", "service": "gold-signal-dashboard"})


async def on_startup(app: web.Application) -> None:
    connector = aiohttp.TCPConnector(limit=30, ssl=True)
    app["http_session"] = aiohttp.ClientSession(connector=connector)


async def on_cleanup(app: web.Application) -> None:
    await app["http_session"].close()


def create_app() -> web.Application:
    app = web.Application()
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)

    app.router.add_get("/", handle_index)
    app.router.add_get("/api/health", handle_health)
    app.router.add_get("/api/live-price", handle_live_price)
    app.router.add_get("/api/watchlist-prices", handle_watchlist_prices)
    app.router.add_get("/api/dashboard", handle_dashboard)
    app.router.add_post("/api/evaluate-entry", handle_evaluate_entry)
    app.router.add_static("/static", FRONTEND_DIR, show_index=False)
    return app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    print(f"Starting Gold & Crypto Signal Dashboard at http://127.0.0.1:{port}")
    web.run_app(create_app(), host="127.0.0.1", port=port)
