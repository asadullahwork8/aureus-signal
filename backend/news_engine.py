"""
Live Public News, Macro Sentiment & Forex Factory Economic Calendar Engine.
Fetches real RSS news feeds (Google News, Yahoo Finance, Forex Factory RSS query)
plus the official Forex Factory Weekly Economic Calendar (High/Medium/Holiday USD & macro events).
"""

import asyncio
import datetime
import email.utils
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple
import aiohttp

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, application/xml, text/xml, */*",
}

# Cache Forex Factory calendar for 10 minutes to respect rate limits
_FF_CACHE: Optional[Tuple[float, List[Dict[str, Any]]]] = None

GOLD_BULLISH_TERMS = [
    ("rate cut", 2.5), ("dovish", 2.5), ("fed cuts", 2.5), ("cut rates", 2.2),
    ("weak dollar", 2.0), ("dollar falls", 2.0), ("dollar weakens", 2.0), ("dxy drops", 2.0),
    ("yields fall", 1.8), ("yields drop", 1.8), ("safe haven", 2.0), ("safe-haven", 2.0),
    ("central bank buying", 2.2), ("geopolitical", 1.5), ("war", 1.4), ("conflict", 1.4),
    ("recession", 1.5), ("rally", 1.4), ("surges", 1.5), ("soars", 1.5), ("breaks out", 1.5),
    ("record high", 1.8), ("all-time high", 1.8), ("bullish", 1.6), ("rebounds", 1.3),
    ("climbs", 1.2), ("rises", 1.1), ("gains", 1.1), ("cooling inflation", 1.4),
    ("soft cpi", 1.6), ("soft pce", 1.6), ("tariff", 1.2), ("uncertainty", 1.2),
]

GOLD_BEARISH_TERMS = [
    ("rate hike", 2.8), ("hawkish", 2.5), ("fed hikes", 2.8), ("higher for longer", 2.2),
    ("tightening", 2.0), ("strong dollar", 2.2), ("dollar surges", 2.2), ("dollar rises", 1.8),
    ("dxy climbs", 2.0), ("dxy surges", 2.0), ("yields rise", 1.8), ("yields surge", 2.0),
    ("sticky inflation", 2.0), ("hot inflation", 2.0), ("hot cpi", 2.0), ("hot pce", 2.0),
    ("falls", 1.3), ("drops", 1.3), ("slips", 1.3), ("declines", 1.3), ("selloff", 1.8),
    ("sell-off", 1.8), ("plunge", 1.8), ("tumbles", 1.7), ("bearish", 1.7),
    ("pressure", 1.3), ("pullback", 1.4), ("correction", 1.4), ("retreats", 1.3),
    ("downside", 1.4), ("loses ground", 1.4), ("weekly loss", 1.5), ("weekly decline", 1.5),
]

CRYPTO_BULLISH_TERMS = [
    ("etf inflow", 2.5), ("inflows", 2.0), ("adoption", 1.8), ("approval", 2.0),
    ("breakout", 1.8), ("rally", 1.6), ("surges", 1.6), ("soars", 1.6), ("bullish", 1.8),
    ("partnership", 1.6), ("upgrade", 1.5), ("accumulation", 1.8), ("whale buying", 2.0),
    ("all-time high", 1.8), ("gains", 1.2), ("rebounds", 1.3), ("rises", 1.2),
]

CRYPTO_BEARISH_TERMS = [
    ("hack", 2.8), ("exploit", 2.8), ("sec lawsuit", 2.5), ("ban", 2.4),
    ("outflow", 2.0), ("liquidation", 1.8), ("crash", 2.2), ("selloff", 2.0),
    ("sell-off", 2.0), ("bearish", 1.8), ("drops", 1.4), ("falls", 1.4), ("plunge", 1.8),
    ("token unlock", 1.8), ("dump", 2.0), ("investigation", 2.0), ("insolvency", 2.8),
]

HIGH_IMPACT_KEYWORDS = [
    "fomc", "federal reserve", "fed ", "cpi", "pce", "inflation", "nonfarm", "nfp",
    "payroll", "interest rate", "powell", "treasury yield", "dxy", "gdp", "jobs report",
    "holiday", "liquidity", "geopolitical", "tariff", "etf", "sec"
]


def _clean_html(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _parse_pubdate(pub_str: str) -> str:
    if not pub_str:
        return ""
    try:
        dt = email.utils.parsedate_to_datetime(pub_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return pub_str[:25]


def _score_headline(title: str, summary: str, is_gold: bool) -> Dict[str, Any]:
    blob = f"{title} {summary}".lower()
    bull_terms = GOLD_BULLISH_TERMS if is_gold else CRYPTO_BULLISH_TERMS
    bear_terms = GOLD_BEARISH_TERMS if is_gold else CRYPTO_BEARISH_TERMS

    bull_score = 0.0
    bear_score = 0.0
    matched = []

    for term, weight in bull_terms:
        if term in blob:
            bull_score += weight
            matched.append(f"+{term}")
    for term, weight in bear_terms:
        if term in blob:
            bear_score += weight
            matched.append(f"-{term}")

    net = bull_score - bear_score
    if net >= 1.2:
        sentiment = "BULLISH"
    elif net <= -1.2:
        sentiment = "BEARISH"
    else:
        sentiment = "NEUTRAL"

    catalysts = [kw.strip().upper() for kw in HIGH_IMPACT_KEYWORDS if kw in blob]
    high_impact = len(catalysts) > 0

    return {
        "sentiment": sentiment,
        "raw_score": round(net, 2),
        "high_impact": high_impact,
        "catalysts": catalysts[:3],
        "matched_terms": matched[:4],
    }


async def _fetch_rss(session: aiohttp.ClientSession, url: str, source_fallback: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    try:
        async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            if resp.status != 200:
                return items
            raw = await resp.text()
        root = ET.fromstring(raw)
        for item in root.findall(".//item")[:10]:
            title = _clean_html(item.findtext("title") or "")
            link = (item.findtext("link") or "").strip()
            pub_date = _parse_pubdate(item.findtext("pubDate") or "")
            desc = _clean_html(item.findtext("description") or "")
            source_el = item.find("source")
            source = source_el.text.strip() if source_el is not None and source_el.text else source_fallback
            if " - " in title and source_fallback in ("Google News", "Forex Factory"):
                parts = title.rsplit(" - ", 1)
                if len(parts[1]) < 40:
                    title = parts[0].strip()
                    if source == source_fallback and source_fallback != "Forex Factory":
                        source = parts[1].strip()
            if source_fallback == "Forex Factory":
                source = "Forex Factory"
            if title:
                items.append({
                    "title": title,
                    "link": link,
                    "published": pub_date,
                    "source": source,
                    "summary": desc[:180],
                })
    except Exception:
        pass
    return items


async def fetch_forexfactory_calendar(session: aiohttp.ClientSession) -> List[Dict[str, Any]]:
    """
    Fetch Forex Factory weekly economic calendar (USD & High-Impact global events).
    Cached for 10 minutes to respect Forex Factory rate limits.
    """
    global _FF_CACHE
    if _FF_CACHE and (time.time() - _FF_CACHE[0] < 600.0):
        return _FF_CACHE[1]

    events: List[Dict[str, Any]] = []
    # Primary: Official JSON feed
    try:
        async with session.get(
            "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
            headers=HEADERS,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            if resp.status == 200:
                raw_list = await resp.json(content_type=None)
                if isinstance(raw_list, list):
                    for ev in raw_list:
                        country = str(ev.get("country", "")).upper()
                        impact = str(ev.get("impact", "")).strip()
                        if country == "USD" or impact == "High":
                            dt_raw = str(ev.get("date", ""))
                            date_utc = dt_raw
                            date_pkt = dt_raw
                            try:
                                dt_obj = datetime.datetime.fromisoformat(dt_raw)
                                dt_u = dt_obj.astimezone(datetime.timezone.utc)
                                dt_p = dt_u + datetime.timedelta(hours=5)
                                date_utc = dt_u.strftime("%a %b %d · %H:%M UTC")
                                date_pkt = dt_p.strftime("%a %b %d · %H:%M PKT")
                            except Exception:
                                pass
                            events.append({
                                "title": str(ev.get("title", "")).strip(),
                                "country": country,
                                "impact": impact,
                                "date_raw": dt_raw,
                                "date_utc": date_utc,
                                "date_pkt": date_pkt,
                                "forecast": str(ev.get("forecast", "") or "—"),
                                "previous": str(ev.get("previous", "") or "—"),
                                "source": "Forex Factory",
                                "url": "https://www.forexfactory.com/calendar",
                            })
    except Exception:
        pass

    # Fallback: XML feed if JSON was rate-limited
    if not events:
        try:
            async with session.get(
                "https://nfs.faireconomy.media/ff_calendar_thisweek.xml",
                headers=HEADERS,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 200:
                    xml_txt = await resp.text()
                    root = ET.fromstring(xml_txt)
                    for el in root.findall(".//event"):
                        country = (el.findtext("country") or "").strip().upper()
                        impact = (el.findtext("impact") or "").strip()
                        if country == "USD" or impact == "High":
                            d_str = (el.findtext("date") or "").strip()
                            t_str = (el.findtext("time") or "").strip()
                            events.append({
                                "title": (el.findtext("title") or "").strip(),
                                "country": country,
                                "impact": impact,
                                "date_raw": f"{d_str} {t_str}",
                                "date_utc": f"{d_str} · {t_str}",
                                "date_pkt": f"{d_str} · {t_str}",
                                "forecast": (el.findtext("forecast") or "—").strip() or "—",
                                "previous": (el.findtext("previous") or "—").strip() or "—",
                                "source": "Forex Factory",
                                "url": (el.findtext("url") or "https://www.forexfactory.com/calendar").strip(),
                            })
        except Exception:
            pass

    # Prioritize USD & High-Impact events
    impact_rank = {"High": 0, "Holiday": 1, "Medium": 2, "Low": 3}
    events.sort(key=lambda e: (0 if e["country"] == "USD" else 1, impact_rank.get(e["impact"], 4), e["date_raw"]))
    events = events[:16]

    if events:
        _FF_CACHE = (time.time(), events)
    elif _FF_CACHE:
        return _FF_CACHE[1]
    return events


COIN_FULL_NAMES = {
    "BTC": "Bitcoin BTC",
    "ETH": "Ethereum ETH",
    "ETC": "Ethereum Classic ETC",
    "SOL": "Solana SOL",
    "XRP": "XRP Ripple",
    "BNB": "BNB Binance Coin",
    "ADA": "Cardano ADA",
    "DOGE": "Dogecoin DOGE",
    "AVAX": "Avalanche AVAX",
    "LINK": "Chainlink LINK",
    "DOT": "Polkadot DOT",
    "MATIC": "Polygon MATIC",
    "POL": "Polygon POL",
    "LTC": "Litecoin LTC",
    "BCH": "Bitcoin Cash BCH",
    "NEAR": "NEAR Protocol",
    "SUI": "Sui crypto",
    "APT": "Aptos APT",
    "ARB": "Arbitrum ARB",
    "OP": "Optimism OP",
    "TON": "Toncoin TON",
    "TRX": "TRON TRX",
    "ATOM": "Cosmos ATOM",
    "FIL": "Filecoin FIL",
    "INJ": "Injective INJ",
    "PEPE": "Pepe coin",
    "SHIB": "Shiba Inu SHIB",
}


async def fetch_asset_news(session: aiohttp.ClientSession, symbol: str = "GOLD") -> Dict[str, Any]:
    sym_upper = symbol.upper()
    is_gold = sym_upper in ("GOLD", "XAUUSD", "PAXGUSDT", "XAUTUSDT", "GC=F")

    if is_gold:
        rss_urls = [
            (f"https://news.google.com/rss/search?q={urllib.parse.quote('XAUUSD gold price Federal Reserve DXY')}&hl=en-US&gl=US&ceid=US:en", "Google News"),
            (f"https://news.google.com/rss/search?q={urllib.parse.quote('gold price forecast resistance support today')}&hl=en-US&gl=US&ceid=US:en", "Google News"),
            (f"https://news.google.com/rss/search?q={urllib.parse.quote('site:forexfactory.com gold OR XAUUSD OR USD OR Fed')}&hl=en-US&gl=US&ceid=US:en", "Forex Factory"),
            ("https://feeds.finance.yahoo.com/rss/2.0/headline?s=GC=F&region=US&lang=en-US", "Yahoo Finance"),
        ]
    else:
        base = sym_upper.replace("USDT", "").replace("USD", "")
        coin_query = COIN_FULL_NAMES.get(base, f"{base} crypto")
        rss_urls = [
            (f"https://news.google.com/rss/search?q={urllib.parse.quote(f'{coin_query} price analysis news')}&hl=en-US&gl=US&ceid=US:en", "Google News"),
            (f"https://news.google.com/rss/search?q={urllib.parse.quote(f'{coin_query} market trading forecast')}&hl=en-US&gl=US&ceid=US:en", "Google News"),
            (f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={base}-USD&region=US&lang=en-US", "Yahoo Finance"),
        ]

    rss_tasks = [_fetch_rss(session, url, src) for url, src in rss_urls]
    if is_gold:
        ff_task = fetch_forexfactory_calendar(session)
        all_res = await asyncio.gather(*rss_tasks, ff_task)
        rss_batches = all_res[:-1]
        ff_calendar = all_res[-1]
    else:
        rss_batches = await asyncio.gather(*rss_tasks)
        ff_calendar = []

    seen_titles = set()
    articles: List[Dict[str, Any]] = []
    for batch in rss_batches:
        for art in batch:
            norm = re.sub(r"[^a-z0-9]", "", art["title"].lower())[:55]
            if norm in seen_titles:
                continue
            seen_titles.add(norm)
            scored = _score_headline(art["title"], art["summary"], is_gold)
            art.update(scored)
            articles.append(art)

    articles.sort(key=lambda x: x.get("published", ""), reverse=True)
    articles = articles[:16]

    bull_count = sum(1 for a in articles if a["sentiment"] == "BULLISH")
    bear_count = sum(1 for a in articles if a["sentiment"] == "BEARISH")
    neutral_count = sum(1 for a in articles if a["sentiment"] == "NEUTRAL")
    high_impact_count = sum(1 for a in articles if a["high_impact"])

    if articles:
        total_raw = sum(a["raw_score"] * (1.35 if a["high_impact"] else 1.0) for a in articles)
        normalized = max(-100.0, min(100.0, (total_raw / max(len(articles), 3)) * 28.0))
    else:
        normalized = 0.0

    if normalized >= 18:
        label = "BULLISH"
    elif normalized <= -18:
        label = "BEARISH"
    else:
        label = "NEUTRAL"

    catalyst_freq: Dict[str, int] = {}
    for a in articles:
        for c in a["catalysts"]:
            catalyst_freq[c] = catalyst_freq.get(c, 0) + 1
    top_catalysts = [k for k, _ in sorted(catalyst_freq.items(), key=lambda kv: kv[1], reverse=True)[:5]]

    usd_high = [e for e in ff_calendar if e["country"] == "USD" and e["impact"] == "High"]
    usd_holidays = [e for e in ff_calendar if e["country"] == "USD" and e["impact"] == "Holiday"]

    return {
        "asset": "GOLD" if is_gold else sym_upper,
        "sentiment_score": round(normalized, 1),
        "sentiment_label": label,
        "counts": {
            "bullish": bull_count,
            "bearish": bear_count,
            "neutral": neutral_count,
            "high_impact": high_impact_count,
            "total": len(articles),
            "ff_high_usd": len(usd_high),
            "ff_holidays": len(usd_holidays),
        },
        "top_catalysts": top_catalysts,
        "articles": articles,
        "forexfactory_calendar": ff_calendar,
        "fetched_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
