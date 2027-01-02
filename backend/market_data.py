"""
Async Live Market Data Fetcher for:
- Binance (Spot & USDT-M Futures)
- Bybit (Spot & Linear Perpetual Futures)
- Yahoo Finance (Gold Fiat COMEX Futures GC=F, US Dollar Index DXY, US 10Y Treasury Yield ^TNX)
"""

import asyncio
import datetime
from typing import Any, Dict, List, Optional
import aiohttp

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}

BINANCE_TF_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "1h", "4h": "4h", "1d": "1d"}
BYBIT_TF_MAP = {"1m": "1", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "4h": "240", "1d": "D"}
YAHOO_TF_MAP = {
    "1m": ("5d", "1m"),
    "5m": ("1mo", "5m"),
    "15m": ("1mo", "15m"),
    "30m": ("1mo", "30m"),
    "1h": ("3mo", "60m"),
    "4h": ("6mo", "60m"),  # resampled to 4h
    "1d": ("2y", "1d"),
}


async def _get_json(session: aiohttp.ClientSession, url: str, timeout: int = 10) -> Optional[Any]:
    try:
        async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status != 200:
                return None
            return await resp.json(content_type=None)
    except Exception:
        return None


async def fetch_binance_candles(
    session: aiohttp.ClientSession,
    symbol: str,
    timeframe: str = "4h",
    market: str = "spot",
    limit: int = 500,
) -> List[Dict[str, Any]]:
    tf = BINANCE_TF_MAP.get(timeframe, "4h")
    urls = (
        [
            f"https://fapi.binance.com/fapi/v1/klines?symbol={symbol}&interval={tf}&limit={limit}",
            f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval={tf}&limit={limit}",
        ]
        if market == "futures"
        else [
            f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={tf}&limit={limit}",
            f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}&interval={tf}&limit={limit}",
        ]
    )
    data = None
    for url in urls:
        data = await _get_json(session, url)
        if isinstance(data, list) and data:
            break
    if not isinstance(data, list):
        return []
    candles = []
    for row in data:
        candles.append({
            "time": int(row[0] // 1000),
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
        })
    return candles


async def fetch_bybit_candles(
    session: aiohttp.ClientSession,
    symbol: str,
    timeframe: str = "4h",
    market: str = "linear",
    limit: int = 500,
) -> List[Dict[str, Any]]:
    tf = BYBIT_TF_MAP.get(timeframe, "240")
    cat = "linear" if market == "futures" else "spot"
    url = f"https://api.bybit.com/v5/market/kline?category={cat}&symbol={symbol}&interval={tf}&limit={limit}"
    data = await _get_json(session, url)
    lst = (data or {}).get("result", {}).get("list", [])
    if not lst:
        return []
    # Bybit returns newest first -> reverse to chronological
    candles = []
    for row in reversed(lst):
        candles.append({
            "time": int(int(row[0]) // 1000),
            "open": float(row[1]),
            "high": float(row[2]),
            "low": float(row[3]),
            "close": float(row[4]),
            "volume": float(row[5]),
        })
    return candles


def _resample_candles(candles: List[Dict[str, Any]], bucket_seconds: int) -> List[Dict[str, Any]]:
    if not candles:
        return []
    buckets: Dict[int, Dict[str, Any]] = {}
    for c in candles:
        b = (c["time"] // bucket_seconds) * bucket_seconds
        if b not in buckets:
            buckets[b] = dict(c, time=b)
        else:
            cur = buckets[b]
            cur["high"] = max(cur["high"], c["high"])
            cur["low"] = min(cur["low"], c["low"])
            cur["close"] = c["close"]
            cur["volume"] += c["volume"]
    return [buckets[k] for k in sorted(buckets.keys())]


async def fetch_yahoo_candles(
    session: aiohttp.ClientSession,
    ticker: str,
    timeframe: str = "4h",
) -> Dict[str, Any]:
    rng, interval = YAHOO_TF_MAP.get(timeframe, ("3mo", "60m"))
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={rng}&interval={interval}"
    data = await _get_json(session, url, timeout=12)
    if not data or not data.get("chart", {}).get("result"):
        return {"candles": [], "meta": {}}
    res = data["chart"]["result"][0]
    meta = res.get("meta", {})
    ts = res.get("timestamp") or []
    quote = (res.get("indicators", {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    vols = quote.get("volume") or []

    candles = []
    for i in range(len(ts)):
        if i >= len(closes) or None in (opens[i], highs[i], lows[i], closes[i]):
            continue
        candles.append({
            "time": int(ts[i]),
            "open": float(opens[i]),
            "high": float(highs[i]),
            "low": float(lows[i]),
            "close": float(closes[i]),
            "volume": float(vols[i] or 0.0),
        })

    if timeframe == "4h" and candles:
        candles = _resample_candles(candles, 4 * 3600)

    return {
        "candles": candles[-500:],
        "meta": {
            "symbol": ticker,
            "price": meta.get("regularMarketPrice") or (candles[-1]["close"] if candles else None),
            "prev_close": meta.get("chartPreviousClose"),
            "currency": meta.get("currency", "USD"),
            "exchange": meta.get("exchangeName", "COMEX"),
        },
    }


_SPOT_BASIS_CACHE: Dict[str, float] = {}


async def fetch_spot_xau_candles(
    session: aiohttp.ClientSession,
    timeframe: str = "15m",
    spot_gold: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Build real-time Spot Gold (XAU/USD) candles aligned exactly to live Swissquote/TradingView
    XAU/USD price. Uses live COMEX Gold (GC=F) OHLCV candles when market is fresh (Mon-Fri),
    falling back to 24/7 Binance PAXG/USDT candles on weekends.
    Historical closed candles use a stable quantized basis offset so every user worldwide sees
    100% identical closed bars and deterministic shared signals, while the live forming candle
    tracks Spot XAU/USD to the exact cent.
    """
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    now_ts = int(now_dt.timestamp())
    gc_res, paxg_candles = await asyncio.gather(
        fetch_yahoo_candles(session, "GC=F", timeframe),
        fetch_binance_candles(session, "PAXGUSDT", timeframe, market="futures", limit=500),
    )
    gc_candles = gc_res.get("candles") or []
    # Prefer real Gold GC=F candles if fresh within last 2 hours (active Forex/COMEX week)
    use_gc = bool(gc_candles) and (timeframe == "1d" or (now_ts - gc_candles[-1]["time"]) <= 7200)
    base_candles = gc_candles if use_gc else (paxg_candles or gc_candles)
    if not base_candles:
        return []

    sg = spot_gold if (spot_gold and spot_gold.get("available")) else await fetch_live_spot_gold(session)
    live_spot = sg.get("price") if (sg and sg.get("available")) else None
    if live_spot is None:
        return base_candles

    raw_offset = float(live_spot) - float(base_candles[-1]["close"])
    basis_key = f"{'gc' if use_gc else 'paxg'}:{now_dt.strftime('%Y-%m-%d-%H')}"
    if basis_key not in _SPOT_BASIS_CACHE:
        # Quantize to nearest $1 so independent serverless instances compute the identical historical basis
        _SPOT_BASIS_CACHE[basis_key] = float(round(raw_offset))
        # Trim old hour keys
        if len(_SPOT_BASIS_CACHE) > 8:
            for k in list(_SPOT_BASIS_CACHE.keys())[:-4]:
                _SPOT_BASIS_CACHE.pop(k, None)
    hist_offset = _SPOT_BASIS_CACHE[basis_key]

    rebased: List[Dict[str, Any]] = []
    for idx, c in enumerate(base_candles):
        o = round(c["open"] + hist_offset, 2)
        h = round(c["high"] + hist_offset, 2)
        l = round(c["low"] + hist_offset, 2)
        cl = round(c["close"] + hist_offset, 2)
        if idx == len(base_candles) - 1:
            live_p = round(float(live_spot), 2)
            cl = live_p
            h = max(h, live_p)
            l = min(l, live_p)
        rebased.append({
            "time": c["time"],
            "open": o,
            "high": h,
            "low": l,
            "close": cl,
            "volume": c["volume"],
        })
    return rebased


async def fetch_exchange_tickers(session: aiohttp.ClientSession, symbol: str = "GOLD") -> Dict[str, Any]:
    """
    Fetch cross-exchange ticker snapshots for Binance Spot/Futures and Bybit Spot/Futures.
    For GOLD, fetches PAXGUSDT on Binance & Bybit plus XAUTUSDT on Bybit.
    """
    sym_upper = symbol.upper()
    is_gold = sym_upper in ("GOLD", "XAUUSD", "PAXGUSDT", "XAUTUSDT", "GC=F")
    primary_crypto = "PAXGUSDT" if is_gold else sym_upper

    tasks = {
        "binance_spot": _get_json(session, f"https://api.binance.com/api/v3/ticker/24hr?symbol={primary_crypto}"),
        "binance_vision": _get_json(session, f"https://data-api.binance.vision/api/v3/ticker/24hr?symbol={primary_crypto}"),
        "binance_perp": _get_json(session, f"https://fapi.binance.com/fapi/v1/ticker/24hr?symbol={primary_crypto}"),
        "binance_funding": _get_json(session, f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={primary_crypto}"),
        "binance_oi": _get_json(session, f"https://fapi.binance.com/fapi/v1/openInterest?symbol={primary_crypto}"),
        "bybit_spot": _get_json(session, f"https://api.bybit.com/v5/market/tickers?category=spot&symbol={primary_crypto}"),
        "bybit_linear": _get_json(session, f"https://api.bybit.com/v5/market/tickers?category=linear&symbol={primary_crypto}"),
    }
    if is_gold:
        tasks["bybit_xaut_spot"] = _get_json(session, "https://api.bybit.com/v5/market/tickers?category=spot&symbol=XAUTUSDT")
        tasks["bybit_xaut_linear"] = _get_json(session, "https://api.bybit.com/v5/market/tickers?category=linear&symbol=XAUTUSDT")

    keys = list(tasks.keys())
    vals = await asyncio.gather(*tasks.values())
    raw = dict(zip(keys, vals))

    def _parse_bybit(d):
        lst = (d or {}).get("result", {}).get("list", [])
        if not lst:
            return None
        t = lst[0]
        return {
            "symbol": t.get("symbol"),
            "last": float(t["lastPrice"]) if t.get("lastPrice") else None,
            "high24h": float(t["highPrice24h"]) if t.get("highPrice24h") else None,
            "low24h": float(t["lowPrice24h"]) if t.get("lowPrice24h") else None,
            "change24h_pct": round(float(t["price24hPcnt"]) * 100, 2) if t.get("price24hPcnt") else None,
            "turnover24h": float(t["turnover24h"]) if t.get("turnover24h") else None,
            "funding_rate": float(t["fundingRate"]) if t.get("fundingRate") not in (None, "") else None,
            "open_interest_usd": float(t["openInterestValue"]) if t.get("openInterestValue") not in (None, "") else None,
        }

    b_spot = raw.get("binance_spot") or raw.get("binance_vision") or {}
    b_perp = raw.get("binance_perp") or {}
    b_fund = raw.get("binance_funding") or {}
    b_oi = raw.get("binance_oi") or {}

    binance_spot = None
    if b_spot.get("lastPrice"):
        binance_spot = {
            "symbol": primary_crypto,
            "last": float(b_spot["lastPrice"]),
            "high24h": float(b_spot["highPrice"]),
            "low24h": float(b_spot["lowPrice"]),
            "change24h_pct": round(float(b_spot["priceChangePercent"]), 2),
            "turnover24h": float(b_spot["quoteVolume"]),
        }

    binance_futures = None
    if b_perp.get("lastPrice"):
        oi_usd = None
        if b_oi.get("openInterest") and b_perp.get("lastPrice"):
            oi_usd = float(b_oi["openInterest"]) * float(b_perp["lastPrice"])
        binance_futures = {
            "symbol": primary_crypto,
            "last": float(b_perp["lastPrice"]),
            "mark_price": float(b_fund["markPrice"]) if b_fund.get("markPrice") else None,
            "high24h": float(b_perp["highPrice"]),
            "low24h": float(b_perp["lowPrice"]),
            "change24h_pct": round(float(b_perp["priceChangePercent"]), 2),
            "turnover24h": float(b_perp["quoteVolume"]),
            "funding_rate": float(b_fund["lastFundingRate"]) if b_fund.get("lastFundingRate") else None,
            "open_interest_usd": oi_usd,
        }

    return {
        "binance_spot": binance_spot,
        "binance_futures": binance_futures,
        "bybit_spot": _parse_bybit(raw.get("bybit_spot")),
        "bybit_futures": _parse_bybit(raw.get("bybit_linear")),
        "bybit_xaut_spot": _parse_bybit(raw.get("bybit_xaut_spot")) if is_gold else None,
        "bybit_xaut_futures": _parse_bybit(raw.get("bybit_xaut_linear")) if is_gold else None,
    }


async def fetch_live_spot_gold(session: aiohttp.ClientSession) -> Dict[str, Any]:
    """
    Fetch real-time Spot Fiat Gold (XAU/USD) Bid/Ask/Mid from Swissquote public BBO feed,
    with gold-api.com fallback.
    """
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    # Forex market hours check: Sunday 22:00 UTC to Friday 22:00 UTC
    wd = now_utc.weekday()  # Mon=0 .. Sun=6
    forex_open = True
    if wd == 5 or (wd == 4 and now_utc.hour >= 22) or (wd == 6 and now_utc.hour < 22):
        forex_open = False

    sq_task = _get_json(
        session,
        "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/USD",
        timeout=6,
    )
    gapi_task = _get_json(session, "https://api.gold-api.com/price/XAU", timeout=6)
    sq_data, gapi_data = await asyncio.gather(sq_task, gapi_task)

    bid = ask = mid = spread = None
    source = None
    ts_str = now_utc.strftime("%H:%M:%S UTC")

    if isinstance(sq_data, list) and sq_data:
        try:
            profiles = sq_data[0].get("spreadProfilePrices") or []
            # Pick tightest available profile (elite/prime/standard)
            best = sorted(profiles, key=lambda p: abs(float(p.get("ask", 0)) - float(p.get("bid", 0))))[0]
            bid = float(best["bid"])
            ask = float(best["ask"])
            mid = (bid + ask) / 2.0
            spread = ask - bid
            source = "Swissquote Live Spot"
        except Exception:
            pass

    if mid is None and isinstance(gapi_data, dict) and gapi_data.get("price"):
        mid = float(gapi_data["price"])
        source = "Gold-API Live Spot"
        if gapi_data.get("updatedAt"):
            ts_str = str(gapi_data["updatedAt"]).replace("T", " ").replace("Z", " UTC")

    return {
        "available": mid is not None,
        "symbol": "XAU/USD",
        "price": round(mid, 2) if mid is not None else None,
        "bid": round(bid, 2) if bid is not None else None,
        "ask": round(ask, 2) if ask is not None else None,
        "spread": round(spread, 2) if spread is not None else None,
        "source": source or "Unavailable",
        "forex_market_status": "OPEN" if forex_open else "WEEKEND / PRE-OPEN",
        "updated_at": ts_str,
    }


async def fetch_macro_snapshot(session: aiohttp.ClientSession) -> Dict[str, Any]:
    """
    Fetch Spot Fiat Gold (XAU/USD), Gold Futures benchmark (GC=F), US Dollar Index (DXY),
    US 10Y Yield (^TNX), and BTC context.
    """
    spot_gold_task = fetch_live_spot_gold(session)
    gc_task = fetch_yahoo_candles(session, "GC=F", "1d")
    dxy_task = fetch_yahoo_candles(session, "DX-Y.NYB", "1d")
    tnx_task = fetch_yahoo_candles(session, "^TNX", "1d")
    btc_task = _get_json(session, "https://data-api.binance.vision/api/v3/ticker/24hr?symbol=BTCUSDT")

    spot_gold, gc, dxy, tnx, btc = await asyncio.gather(
        spot_gold_task, gc_task, dxy_task, tnx_task, btc_task
    )

    def _summarize(obj: Dict[str, Any], name: str) -> Dict[str, Any]:
        candles = obj.get("candles") or []
        if not candles:
            return {"name": name, "available": False}
        last = candles[-1]["close"]
        prev = candles[-2]["close"] if len(candles) >= 2 else last
        chg_pct = ((last - prev) / prev * 100) if prev else 0.0
        high_30 = max(c["high"] for c in candles[-22:])
        low_30 = min(c["low"] for c in candles[-22:])
        high_6m = max(c["high"] for c in candles[-126:])
        low_6m = min(c["low"] for c in candles[-126:])
        ema20 = _simple_ema([c["close"] for c in candles], 20)
        ema50 = _simple_ema([c["close"] for c in candles], 50)
        trend = "BULLISH" if (ema20 and ema50 and last > ema20 > ema50) else (
            "BEARISH" if (ema20 and ema50 and last < ema20 < ema50) else "NEUTRAL"
        )
        last_dt = datetime.datetime.fromtimestamp(candles[-1]["time"], datetime.timezone.utc).strftime("%Y-%m-%d")
        return {
            "name": name,
            "available": True,
            "price": round(last, 3),
            "change_pct": round(chg_pct, 2),
            "ema20": round(ema20, 3) if ema20 else None,
            "ema50": round(ema50, 3) if ema50 else None,
            "high_30d": round(high_30, 3),
            "low_30d": round(low_30, 3),
            "high_6m": round(high_6m, 3),
            "low_6m": round(low_6m, 3),
            "trend": trend,
            "as_of": last_dt,
        }

    dxy_sum = _summarize(dxy, "US Dollar Index (DXY)")
    tnx_sum = _summarize(tnx, "US 10Y Treasury Yield")
    gc_sum = _summarize(gc, "COMEX Gold Futures (GC=F)")

    # Compute macro impact score on Gold in [-100, +100]
    # Strong DXY & Rising Yields = Bearish for Gold
    macro_score = 0.0
    notes = []
    if dxy_sum.get("available"):
        if dxy_sum["trend"] == "BULLISH":
            macro_score -= 40
            notes.append(f"DXY is in an uptrend ({dxy_sum['price']}, above EMA20/50) — headwind for Gold.")
        elif dxy_sum["trend"] == "BEARISH":
            macro_score += 40
            notes.append(f"DXY is weakening ({dxy_sum['price']}, below EMA20/50) — tailwind for Gold.")
        else:
            notes.append(f"DXY is consolidating near {dxy_sum['price']}.")
        if dxy_sum["price"] >= 105.0:
            macro_score -= 15
            notes.append("Elevated DXY (>105) caps aggressive upside bounces in XAU/USD.")

    if tnx_sum.get("available"):
        if tnx_sum["price"] >= 4.75:
            macro_score -= 25
            notes.append(f"US 10Y Yield elevated at {tnx_sum['price']}% — raises opportunity cost of holding Gold.")
        elif tnx_sum["trend"] == "BEARISH":
            macro_score += 25
            notes.append(f"Falling US 10Y yields ({tnx_sum['price']}%) support Gold upside.")
        else:
            notes.append(f"US 10Y Yield steady near {tnx_sum['price']}%.")

    macro_score = max(-100.0, min(100.0, macro_score))
    macro_bias = "BULLISH" if macro_score >= 20 else ("BEARISH" if macro_score <= -20 else "NEUTRAL")

    btc_info = None
    if isinstance(btc, dict) and btc.get("lastPrice"):
        btc_info = {
            "price": round(float(btc["lastPrice"]), 2),
            "change24h_pct": round(float(btc["priceChangePercent"]), 2),
        }

    return {
        "spot_gold": spot_gold,
        "gold_fiat": gc_sum,
        "dxy": dxy_sum,
        "us10y": tnx_sum,
        "btc_context": btc_info,
        "macro_score": round(macro_score, 1),
        "macro_bias": macro_bias,
        "notes": notes,
        "gold_fiat_daily_candles": gc.get("candles") or [],
    }


def _simple_ema(values: List[float], period: int) -> Optional[float]:
    if len(values) < period:
        return None
    k = 2.0 / (period + 1)
    e = sum(values[:period]) / period
    for v in values[period:]:
        e = v * k + e * (1.0 - k)
    return e


_FNG_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}


async def fetch_crypto_fear_greed(session: aiohttp.ClientSession) -> Dict[str, Any]:
    """
    Fetches live official Crypto Fear & Greed Index (0-100) from Alternative.me API,
    cached for 10 minutes with yesterday's comparison delta.
    """
    import time as _t
    now_t = _t.time()
    if _FNG_CACHE["data"] and (now_t - _FNG_CACHE["ts"] < 600.0):
        return _FNG_CACHE["data"]

    raw = await _get_json(session, "https://api.alternative.me/fng/?limit=2", timeout=8)
    items = (raw or {}).get("data") or []
    if items:
        try:
            cur_v = int(items[0]["value"])
            prev_v = int(items[1]["value"]) if len(items) > 1 else cur_v
            cls = str(items[0].get("value_classification") or "Neutral")
            out = {
                "available": True,
                "value": max(0, min(100, cur_v)),
                "prev_value": max(0, min(100, prev_v)),
                "delta": cur_v - prev_v,
                "label": cls.upper(),
                "source": "Alternative.me Live",
            }
            _FNG_CACHE["ts"] = now_t
            _FNG_CACHE["data"] = out
            return out
        except Exception:
            pass
    if _FNG_CACHE["data"]:
        return _FNG_CACHE["data"]
    return {"available": False}


async def fetch_order_book_and_order_flow(
    session: aiohttp.ClientSession,
    symbol: str = "GOLD",
    exchange: str = "spot_xau",
    market: str = "futures",
    spot_gold: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Fetches live L2 Order Book depth (top 50 bids & asks) + recent aggressive Order Flow trades
    (Buy vs Sell Delta / CVD) from Binance & Bybit, computes Liquidity Walls (major resting
    Bid/Ask USD clusters), Bid-Ask Imbalance %, and Order Flow Bias (-100 to +100).
    For Spot Gold (XAU/USD), reads PAXGUSDT / XAUTUSDT institutional order books and aligns
    wall price levels seamlessly to live Spot XAU/USD.
    """
    sym_u = symbol.upper().strip()
    is_gold = sym_u in ("GOLD", "XAUUSD", "PAXGUSDT", "XAUTUSDT", "GC=F")
    ob_symbol = "XAUTUSDT" if (is_gold and exchange == "bybit_xaut") else ("PAXGUSDT" if is_gold else (sym_u if sym_u.endswith(("USDT", "USD")) else f"{sym_u}USDT"))

    # Fetch L2 Order Book + Recent AggTrades in parallel (with fallback endpoints)
    use_bybit = exchange in ("bybit", "bybit_xaut")
    by_cat = "linear" if market == "futures" else "spot"

    if use_bybit:
        depth_urls = [
            ("bybit", f"https://api.bybit.com/v5/market/orderbook?category={by_cat}&symbol={ob_symbol}&limit=50"),
            ("binance", f"https://data-api.binance.vision/api/v3/depth?symbol={ob_symbol}&limit=50"),
        ]
        trade_urls = [
            ("bybit", f"https://api.bybit.com/v5/market/recent-trade?category={by_cat}&symbol={ob_symbol}&limit=100"),
            ("binance", f"https://data-api.binance.vision/api/v3/trades?symbol={ob_symbol}&limit=100"),
        ]
    else:
        depth_urls = (
            [
                ("binance", f"https://fapi.binance.com/fapi/v1/depth?symbol={ob_symbol}&limit=50"),
                ("binance", f"https://data-api.binance.vision/api/v3/depth?symbol={ob_symbol}&limit=50"),
                ("bybit", f"https://api.bybit.com/v5/market/orderbook?category=linear&symbol={ob_symbol}&limit=50"),
            ]
            if market == "futures"
            else [
                ("binance", f"https://api.binance.com/api/v3/depth?symbol={ob_symbol}&limit=50"),
                ("binance", f"https://data-api.binance.vision/api/v3/depth?symbol={ob_symbol}&limit=50"),
                ("bybit", f"https://api.bybit.com/v5/market/orderbook?category=spot&symbol={ob_symbol}&limit=50"),
            ]
        )
        trade_urls = (
            [
                ("binance", f"https://fapi.binance.com/fapi/v1/aggTrades?symbol={ob_symbol}&limit=100"),
                ("binance", f"https://data-api.binance.vision/api/v3/trades?symbol={ob_symbol}&limit=100"),
            ]
            if market == "futures"
            else [
                ("binance", f"https://api.binance.com/api/v3/trades?symbol={ob_symbol}&limit=100"),
                ("binance", f"https://data-api.binance.vision/api/v3/trades?symbol={ob_symbol}&limit=100"),
            ]
        )

    async def _fetch_depth():
        for src, url in depth_urls:
            d = await _get_json(session, url, timeout=7)
            if not d:
                continue
            if src == "bybit":
                res = d.get("result") or {}
                b = res.get("b") or []
                a = res.get("a") or []
                if b and a:
                    return src, [(float(x[0]), float(x[1])) for x in b], [(float(x[0]), float(x[1])) for x in a]
            else:
                b = d.get("bids") or []
                a = d.get("asks") or []
                if b and a:
                    return src, [(float(x[0]), float(x[1])) for x in b], [(float(x[0]), float(x[1])) for x in a]
        return None, [], []

    async def _fetch_trades():
        for src, url in trade_urls:
            d = await _get_json(session, url, timeout=7)
            if not d:
                continue
            if src == "bybit":
                lst = (d.get("result") or {}).get("list") or []
                if lst:
                    return src, lst
            elif isinstance(d, list) and d:
                return src, d
        return None, []

    (depth_src, bids, asks), (trade_src, trades) = await asyncio.gather(_fetch_depth(), _fetch_trades())

    if not bids or not asks:
        return {
            "available": False,
            "source": "Unavailable",
            "bid_vol_usd": 0.0,
            "ask_vol_usd": 0.0,
            "bid_pct": 50.0,
            "ask_pct": 50.0,
            "imbalance_pct": 0.0,
            "buy_flow_usd": 0.0,
            "sell_flow_usd": 0.0,
            "order_flow_delta_pct": 0.0,
            "bid_walls": [],
            "ask_walls": [],
            "liquidity_bias": "NEUTRAL",
            "order_flow_score": 0.0,
            "summary": "Order book feed temporarily unavailable.",
        }

    # Rebase order book prices to Spot XAU/USD if viewing spot_xau so liquidity walls match the chart!
    mid_ob = (bids[0][0] + asks[0][0]) / 2.0
    price_offset = 0.0
    if is_gold and exchange == "spot_xau" and spot_gold and spot_gold.get("available") and spot_gold.get("price"):
        price_offset = float(spot_gold["price"]) - mid_ob

    dec = 2 if (mid_ob + price_offset) >= 100 else (4 if (mid_ob + price_offset) >= 1 else 6)

    bid_rows = [(round(p + price_offset, dec), q, p * q) for p, q in bids]
    ask_rows = [(round(p + price_offset, dec), q, p * q) for p, q in asks]

    bid_vol_usd = sum(x[2] for x in bid_rows)
    ask_vol_usd = sum(x[2] for x in ask_rows)
    total_book = max(bid_vol_usd + ask_vol_usd, 1e-6)
    bid_pct = round((bid_vol_usd / total_book) * 100.0, 1)
    ask_pct = round(100.0 - bid_pct, 1)
    imbalance_pct = round(((bid_vol_usd - ask_vol_usd) / total_book) * 100.0, 1)

    # Top 3 largest Bid Liquidity Walls (Support) & Ask Liquidity Walls (Resistance)
    top_bids = sorted(bid_rows, key=lambda x: x[2], reverse=True)[:3]
    top_asks = sorted(ask_rows, key=lambda x: x[2], reverse=True)[:3]
    bid_walls = [{"price": x[0], "qty": round(x[1], 3), "usd": round(x[2], 0)} for x in sorted(top_bids, key=lambda x: x[0], reverse=True)]
    ask_walls = [{"price": x[0], "qty": round(x[1], 3), "usd": round(x[2], 0)} for x in sorted(top_asks, key=lambda x: x[0])]

    # Compute real Aggressive Order Flow Delta + Price-Level Footprint Ladder (Bid vs Ask clusters)
    buy_flow_usd = 0.0
    sell_flow_usd = 0.0
    # Bin step for footprint ladder around mid price
    step_p = max(round((mid_ob + price_offset) * 0.00025, dec), 10 ** (-dec))
    ladder_bins: Dict[float, Dict[str, float]] = {}

    for tr in trades:
        if trade_src == "bybit":
            p = float(tr.get("price", 0))
            q = float(tr.get("size", 0))
            is_buy_aggr = str(tr.get("side", "")).lower() == "buy"
        else:
            p = float(tr.get("p", tr.get("price", 0)))
            q = float(tr.get("q", tr.get("qty", 0)))
            is_maker_buyer = tr.get("m", tr.get("isBuyerMaker", False))
            is_buy_aggr = not bool(is_maker_buyer)
        notional = p * q
        adj_p = p + price_offset
        lvl = round(round(adj_p / step_p) * step_p, dec)
        slot = ladder_bins.setdefault(lvl, {"bid_usd": 0.0, "ask_usd": 0.0})
        if is_buy_aggr:
            buy_flow_usd += notional
            slot["ask_usd"] += notional
        else:
            sell_flow_usd += notional
            slot["bid_usd"] += notional

    footprint_ladder = [
        {
            "price": lvl,
            "bid_usd": round(vals["bid_usd"], 0),
            "ask_usd": round(vals["ask_usd"], 0),
            "delta_usd": round(vals["ask_usd"] - vals["bid_usd"], 0),
            "imbalance": (
                "BUY" if vals["ask_usd"] >= max(vals["bid_usd"], 1.0) * 2.5
                else ("SELL" if vals["bid_usd"] >= max(vals["ask_usd"], 1.0) * 2.5 else "EVEN")
            ),
        }
        for lvl, vals in sorted(ladder_bins.items(), key=lambda kv: kv[0], reverse=True)
    ][:10]

    total_flow = max(buy_flow_usd + sell_flow_usd, 1e-6)
    delta_pct = round(((buy_flow_usd - sell_flow_usd) / total_flow) * 100.0, 1) if (buy_flow_usd + sell_flow_usd) > 0 else 0.0

    # Combined Liquidity & Order Flow Score (-100 to +100)
    of_score = round(max(-100.0, min(100.0, imbalance_pct * 0.65 + delta_pct * 0.55)), 1)
    if of_score >= 12:
        liq_bias = "BULLISH"
    elif of_score <= -12:
        liq_bias = "BEARISH"
    else:
        liq_bias = "NEUTRAL"

    top_bid_p = bid_walls[0]["price"] if bid_walls else None
    top_ask_p = ask_walls[0]["price"] if ask_walls else None
    summary = (
        f"Book Imbalance {imbalance_pct:+.1f}% ({bid_pct}% Bids / {ask_pct}% Asks) · "
        f"Order Flow Delta {delta_pct:+.1f}% · "
        f"Key Bid Wall: {top_bid_p} · Key Ask Wall: {top_ask_p}"
    )

    return {
        "available": True,
        "source": f"{(depth_src or 'exchange').upper()} L2 ({ob_symbol})",
        "bid_vol_usd": round(bid_vol_usd, 0),
        "ask_vol_usd": round(ask_vol_usd, 0),
        "bid_pct": bid_pct,
        "ask_pct": ask_pct,
        "imbalance_pct": imbalance_pct,
        "buy_flow_usd": round(buy_flow_usd, 0),
        "sell_flow_usd": round(sell_flow_usd, 0),
        "order_flow_delta_pct": delta_pct,
        "bid_walls": bid_walls,
        "ask_walls": ask_walls,
        "footprint_ladder": footprint_ladder,
        "liquidity_bias": liq_bias,
        "order_flow_score": of_score,
        "summary": summary,
    }
