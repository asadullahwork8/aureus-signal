"""
Technical Analysis, Automatic Resistance/Support Detection,
Projected Upside High, Multi-Factor Signal Engine (Swing & Intraday Modes),
Session VWAP / PDH / PDL / Asian Range, and Custom Entry SL/TP Calculator.
"""

import datetime
import math
from typing import Any, Dict, List, Optional, Tuple
from backend.patterns_outlook import (
    detect_chart_patterns_and_structure,
    build_market_outlook_report,
)


def _decimals_for_price(price: float) -> int:
    if price >= 100:
        return 2
    if price >= 1:
        return 4
    return 6


def _r(val: Optional[float], price_ref: float) -> Optional[float]:
    if val is None or math.isnan(val) or math.isinf(val):
        return None
    return round(val, _decimals_for_price(price_ref))


def ema_series(closes: List[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(closes)
    if len(closes) < period:
        return out
    k = 2.0 / (period + 1)
    e = sum(closes[:period]) / period
    out[period - 1] = e
    for i in range(period, len(closes)):
        e = closes[i] * k + e * (1.0 - k)
        out[i] = e
    return out


def rsi_series(closes: List[float], period: int = 14) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(closes)
    if len(closes) < period + 1:
        return out
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    avg_g = sum(gains[:period]) / period
    avg_l = sum(losses[:period]) / period
    out[period] = 100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 2)
    for i in range(period, len(gains)):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        out[i + 1] = 100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 2)
    return out


def rsi_calc(closes: List[float], period: int = 14) -> Optional[float]:
    s = rsi_series(closes, period)
    return s[-1] if s else None


def macd_series(closes: List[float]) -> Dict[str, List[Optional[float]]]:
    n = len(closes)
    macd_out: List[Optional[float]] = [None] * n
    sig_out: List[Optional[float]] = [None] * n
    hist_out: List[Optional[float]] = [None] * n
    if n < 35:
        return {"macd": macd_out, "signal": sig_out, "histogram": hist_out}
    e12 = ema_series(closes, 12)
    e26 = ema_series(closes, 26)
    valid_idx = [i for i in range(n) if e12[i] is not None and e26[i] is not None]
    macd_vals = [e12[i] - e26[i] for i in valid_idx]
    sig_vals = ema_series(macd_vals, 9)
    for k, orig_i in enumerate(valid_idx):
        m = macd_vals[k]
        s = sig_vals[k]
        macd_out[orig_i] = round(m, 4)
        if s is not None:
            sig_out[orig_i] = round(s, 4)
            hist_out[orig_i] = round(m - s, 4)
    return {"macd": macd_out, "signal": sig_out, "histogram": hist_out}


def macd_calc(closes: List[float]) -> Dict[str, Optional[float]]:
    ms = macd_series(closes)
    return {
        "macd": ms["macd"][-1] if ms["macd"] else None,
        "signal": ms["signal"][-1] if ms["signal"] else None,
        "histogram": ms["histogram"][-1] if ms["histogram"] else None,
    }


def stoch_rsi_series(
    closes: List[float],
    rsi_period: int = 14,
    stoch_period: int = 14,
    k_smooth: int = 3,
    d_smooth: int = 3,
) -> Dict[str, Any]:
    n = len(closes)
    k_out: List[Optional[float]] = [None] * n
    d_out: List[Optional[float]] = [None] * n
    r_arr = rsi_series(closes, rsi_period)
    raw_stoch: List[Optional[float]] = [None] * n
    for i in range(n):
        if r_arr[i] is None or i < rsi_period + stoch_period - 1:
            continue
        win = [r_arr[j] for j in range(i - stoch_period + 1, i + 1) if r_arr[j] is not None]
        if len(win) < stoch_period:
            continue
        lo, hi = min(win), max(win)
        raw_stoch[i] = 50.0 if hi == lo else ((r_arr[i] - lo) / (hi - lo)) * 100.0

    # Smooth %K (SMA of raw_stoch)
    for i in range(n):
        if raw_stoch[i] is None:
            continue
        win = [raw_stoch[j] for j in range(max(0, i - k_smooth + 1), i + 1) if raw_stoch[j] is not None]
        if len(win) == k_smooth:
            k_out[i] = round(sum(win) / k_smooth, 2)

    # Smooth %D (SMA of %K)
    for i in range(n):
        if k_out[i] is None:
            continue
        win = [k_out[j] for j in range(max(0, i - d_smooth + 1), i + 1) if k_out[j] is not None]
        if len(win) == d_smooth:
            d_out[i] = round(sum(win) / d_smooth, 2)

    return {
        "k": k_out,
        "d": d_out,
        "latest_k": k_out[-1] if k_out else None,
        "latest_d": d_out[-1] if d_out else None,
    }


def volume_profile_calc(candles: List[Dict[str, Any]], num_bins: int = 24) -> Dict[str, Any]:
    """
    Compute Visible Range Volume Profile (VPVR) with POC (Point of Control),
    VAH (Value Area High), and VAL (Value Area Low).
    """
    recent = candles[-160:] if len(candles) > 160 else candles
    if not recent:
        return {"bins": [], "poc": None, "vah": None, "val": None}
    cur = recent[-1]["close"]
    lo = min(c["low"] for c in recent)
    hi = max(c["high"] for c in recent)
    if hi <= lo:
        return {"bins": [], "poc": _r(cur, cur), "vah": _r(cur, cur), "val": _r(cur, cur)}

    step = (hi - lo) / num_bins
    bins = [
        {
            "price_low": lo + i * step,
            "price_high": lo + (i + 1) * step,
            "price_mid": lo + (i + 0.5) * step,
            "buy_vol": 0.0,
            "sell_vol": 0.0,
            "total_vol": 0.0,
        }
        for i in range(num_bins)
    ]

    for c in recent:
        vol = c.get("volume", 0.0)
        if vol <= 0:
            vol = max(abs(c["high"] - c["low"]), cur * 0.0002)
        c_lo, c_hi = c["low"], c["high"]
        is_bull = c["close"] >= c["open"]
        i_start = max(0, min(num_bins - 1, int((c_lo - lo) / step)))
        i_end = max(0, min(num_bins - 1, int((c_hi - lo) / step)))
        span = max(1, i_end - i_start + 1)
        per_bin = vol / span
        for idx in range(i_start, i_end + 1):
            if is_bull:
                bins[idx]["buy_vol"] += per_bin * 0.65
                bins[idx]["sell_vol"] += per_bin * 0.35
            else:
                bins[idx]["sell_vol"] += per_bin * 0.65
                bins[idx]["buy_vol"] += per_bin * 0.35
            bins[idx]["total_vol"] += per_bin

    max_vol = max((b["total_vol"] for b in bins), default=1.0) or 1.0
    total_all = sum(b["total_vol"] for b in bins) or 1.0
    poc_idx = max(range(num_bins), key=lambda i: bins[i]["total_vol"])

    # Value Area (70% volume around POC)
    va_set = {poc_idx}
    va_vol = bins[poc_idx]["total_vol"]
    left_i, right_i = poc_idx - 1, poc_idx + 1
    while va_vol / total_all < 0.70 and (left_i >= 0 or right_i < num_bins):
        lv = bins[left_i]["total_vol"] if left_i >= 0 else -1
        rv = bins[right_i]["total_vol"] if right_i < num_bins else -1
        if rv >= lv and right_i < num_bins:
            va_set.add(right_i)
            va_vol += rv
            right_i += 1
        elif left_i >= 0:
            va_set.add(left_i)
            va_vol += lv
            left_i -= 1
        else:
            break

    vah = bins[max(va_set)]["price_high"]
    val = bins[min(va_set)]["price_low"]
    poc = bins[poc_idx]["price_mid"]

    out_bins = []
    for i, b in enumerate(bins):
        out_bins.append({
            "price_low": _r(b["price_low"], cur),
            "price_high": _r(b["price_high"], cur),
            "price_mid": _r(b["price_mid"], cur),
            "buy_vol": round(b["buy_vol"], 2),
            "sell_vol": round(b["sell_vol"], 2),
            "total_vol": round(b["total_vol"], 2),
            "pct_of_max": round((b["total_vol"] / max_vol) * 100.0, 1),
            "is_poc": i == poc_idx,
            "in_va": i in va_set,
        })

    return {
        "bins": out_bins,
        "poc": _r(poc, cur),
        "vah": _r(vah, cur),
        "val": _r(val, cur),
    }


def atr_calc(candles: List[Dict[str, Any]], period: int = 14) -> Optional[float]:
    if len(candles) < period + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = (val * (period - 1) + tr) / period
    return val


def bollinger_calc(closes: List[float], period: int = 20, mult: float = 2.0) -> Dict[str, Optional[float]]:
    if len(closes) < period:
        return {"upper": None, "middle": None, "lower": None}
    window = closes[-period:]
    mean = sum(window) / period
    var = sum((x - mean) ** 2 for x in window) / period
    std = math.sqrt(var)
    return {
        "upper": mean + mult * std,
        "middle": mean,
        "lower": mean - mult * std,
    }


def compute_vwap_series(candles: List[Dict[str, Any]]) -> List[Optional[float]]:
    """
    Session-anchored daily VWAP (resets at 00:00 UTC each day).
    Uses typical price * volume, falling back to equal weight if volume is 0.
    """
    out: List[Optional[float]] = []
    cur_day = None
    cum_pv = 0.0
    cum_v = 0.0
    for c in candles:
        dt = datetime.datetime.fromtimestamp(c["time"], datetime.timezone.utc)
        day_key = (dt.year, dt.month, dt.day)
        if day_key != cur_day:
            cur_day = day_key
            cum_pv = 0.0
            cum_v = 0.0
        tp = (c["high"] + c["low"] + c["close"]) / 3.0
        vol = c["volume"] if c.get("volume", 0.0) > 0 else 1.0
        cum_pv += tp * vol
        cum_v += vol
        out.append(cum_pv / cum_v if cum_v > 0 else tp)
    return out


def get_trading_session_info() -> Dict[str, Any]:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_pkt = now_utc + datetime.timedelta(hours=5)
    h = now_utc.hour
    wd = now_utc.weekday()  # 0=Mon .. 6=Sun

    is_weekend = wd == 5 or (wd == 4 and h >= 22) or (wd == 6 and h < 22)
    if is_weekend:
        name = "Weekend / Crypto-Only"
        quality = "LOW LIQUIDITY"
        quality_tone = "gold"
        advice = "Forex Gold is closed until Sunday 22:00 UTC (03:00 PKT). Trade smaller size on PAXG/XAUT or wait for London/NY."
    elif 12 <= h < 16:
        name = "London–NY Overlap"
        quality = "PEAK LIQUIDITY"
        quality_tone = "green"
        advice = "Prime intraday Gold window (17:00–21:00 PKT). Highest volume & cleanest breakouts/rejections."
    elif 7 <= h < 12:
        name = "London Session"
        quality = "HIGH VOLATILITY"
        quality_tone = "green"
        advice = "Strong European institutional flow (12:00–17:00 PKT). Watch sweeps of Asian High/Low."
    elif 16 <= h < 21:
        name = "New York Session"
        quality = "ACTIVE FLOW"
        quality_tone = "gold"
        advice = "US macro & yield-driven session (21:00–02:00 PKT). Respect VWAP and US news spikes."
    elif 0 <= h < 7:
        name = "Asian Session"
        quality = "RANGE BUILD"
        quality_tone = "gold"
        advice = "Tighter range building (05:00–12:00 PKT). Mark Asian High/Low for London sweeps."
    else:
        name = "NY Close / Rollover"
        quality = "THIN LIQUIDITY"
        quality_tone = "red"
        advice = "Late rollover window (02:00–05:00 PKT). Wider spreads — avoid tight intraday stop-losses."

    return {
        "session_name": name,
        "quality": quality,
        "quality_tone": quality_tone,
        "advice": advice,
        "utc_time": now_utc.strftime("%H:%M UTC"),
        "pkt_time": now_pkt.strftime("%H:%M PKT"),
        "is_weekend": is_weekend,
    }


def compute_intraday_context(
    candles: List[Dict[str, Any]],
    anchor_1h_candles: List[Dict[str, Any]],
    daily_candles: List[Dict[str, Any]],
    current_price: float,
    vwap_val: Optional[float],
) -> Dict[str, Any]:
    session = get_trading_session_info()

    # Previous Day High/Low & Today Open/High/Low from daily candles
    pdh = pdl = day_open = day_high = day_low = None
    if len(daily_candles) >= 2:
        prev_d = daily_candles[-2]
        curr_d = daily_candles[-1]
        pdh = prev_d["high"]
        pdl = prev_d["low"]
        day_open = curr_d["open"]
        day_high = curr_d["high"]
        day_low = curr_d["low"]
    elif len(daily_candles) == 1:
        curr_d = daily_candles[-1]
        day_open = curr_d["open"]
        day_high = curr_d["high"]
        day_low = curr_d["low"]

    # Asian Session High / Low (00:00 - 07:00 UTC of the latest trading day present in 1h/active candles)
    src = anchor_1h_candles if len(anchor_1h_candles) >= 12 else candles
    asia_high = asia_low = None
    if src:
        latest_dt = datetime.datetime.fromtimestamp(src[-1]["time"], datetime.timezone.utc)
        latest_day = (latest_dt.year, latest_dt.month, latest_dt.day)
        asia_bars = [
            c for c in src
            if (
                datetime.datetime.fromtimestamp(c["time"], datetime.timezone.utc).year,
                datetime.datetime.fromtimestamp(c["time"], datetime.timezone.utc).month,
                datetime.datetime.fromtimestamp(c["time"], datetime.timezone.utc).day,
            ) == latest_day
            and 0 <= datetime.datetime.fromtimestamp(c["time"], datetime.timezone.utc).hour < 7
        ]
        if asia_bars:
            asia_high = max(c["high"] for c in asia_bars)
            asia_low = min(c["low"] for c in asia_bars)

    vwap_bias = "NEUTRAL"
    vwap_diff_pct = 0.0
    if vwap_val:
        vwap_diff_pct = round(((current_price - vwap_val) / vwap_val) * 100.0, 3)
        if current_price > vwap_val * 1.0004:
            vwap_bias = "ABOVE VWAP (Bullish Intraday)"
        elif current_price < vwap_val * 0.9996:
            vwap_bias = "BELOW VWAP (Bearish Intraday)"
        else:
            vwap_bias = "AT VWAP (Fair Value Equilibrium)"

    return {
        "session": session,
        "vwap": _r(vwap_val, current_price),
        "vwap_bias": vwap_bias,
        "vwap_diff_pct": vwap_diff_pct,
        "pdh": _r(pdh, current_price),
        "pdl": _r(pdl, current_price),
        "day_open": _r(day_open, current_price),
        "day_high": _r(day_high, current_price),
        "day_low": _r(day_low, current_price),
        "asia_high": _r(asia_high, current_price),
        "asia_low": _r(asia_low, current_price),
    }


def _find_pivot_levels(candles: List[Dict[str, Any]], window: int = 3) -> Tuple[List[float], List[float]]:
    highs, lows = [], []
    n = len(candles)
    for i in range(window, n - window):
        h_slice = [candles[j]["high"] for j in range(i - window, i + window + 1)]
        l_slice = [candles[j]["low"] for j in range(i - window, i + window + 1)]
        if candles[i]["high"] == max(h_slice):
            highs.append(candles[i]["high"])
        if candles[i]["low"] == min(l_slice):
            lows.append(candles[i]["low"])
    return highs, lows


def _cluster_levels(raw_levels: List[float], tolerance: float) -> List[Dict[str, Any]]:
    if not raw_levels:
        return []
    sorted_lvls = sorted(raw_levels)
    clusters: List[List[float]] = []
    for lvl in sorted_lvls:
        if not clusters or abs(lvl - (sum(clusters[-1]) / len(clusters[-1]))) > tolerance:
            clusters.append([lvl])
        else:
            clusters[-1].append(lvl)
    return [
        {"price": sum(c) / len(c), "touches": len(c)}
        for c in clusters
    ]


def detect_support_resistance(
    candles: List[Dict[str, Any]],
    daily_candles: List[Dict[str, Any]],
    current_price: float,
    atr_val: float,
    daily_atr: float,
    ema20_d: Optional[float],
    ema50_d: Optional[float],
    ema200_d: Optional[float],
) -> Dict[str, Any]:
    """
    Swing-mode Support & Resistance (4H / 1D multi-day structure).
    """
    base_atr = max(daily_atr or 0.0, atr_val or 0.0, current_price * 0.008)
    tol = max(base_atr * 0.45, current_price * 0.005)
    min_gap = max(base_atr * 0.65, current_price * 0.009)

    tf_highs, tf_lows = _find_pivot_levels(candles, window=3)
    d_highs, d_lows = _find_pivot_levels(daily_candles, window=3) if len(daily_candles) >= 15 else ([], [])

    extra_res, extra_sup = [], []
    if daily_candles:
        recent_14 = daily_candles[-14:]
        recent_60 = daily_candles[-60:]
        extra_res.extend([max(c["high"] for c in recent_14), max(c["high"] for c in recent_60)])
        extra_sup.extend([min(c["low"] for c in recent_14), min(c["low"] for c in recent_60)])
    for e in (ema20_d, ema50_d, ema200_d):
        if e:
            (extra_res if e > current_price else extra_sup).append(e)

    all_res_raw = [p for p in (tf_highs + d_highs + extra_res) if p > current_price * 1.003]
    all_sup_raw = [p for p in (tf_lows + d_lows + extra_sup) if p < current_price * 0.997]

    res_clusters = sorted(_cluster_levels(all_res_raw, tol), key=lambda x: x["price"])
    sup_clusters = sorted(_cluster_levels(all_sup_raw, tol), key=lambda x: x["price"], reverse=True)

    return _finalize_sr_zones(
        res_clusters, sup_clusters, current_price, tol, min_gap,
        fallback_step=max(base_atr * 1.35, current_price * 0.018),
        res_labels=[
            ("R1", "Immediate Resistance / Supply Zone"),
            ("R2", "Key Swing Resistance"),
            ("R3", "Major Structural Ceiling"),
        ],
        sup_labels=[
            ("S1", "Immediate Support / Floor"),
            ("S2", "Critical Pivot Support"),
            ("S3", "Major Macro Demand Zone"),
        ],
    )


def detect_intraday_support_resistance(
    candles: List[Dict[str, Any]],
    anchor_1h_candles: List[Dict[str, Any]],
    current_price: float,
    atr_tf: float,
    atr_1h: float,
    intraday_ctx: Dict[str, Any],
    ema21: Optional[float],
    ema50: Optional[float],
) -> Dict[str, Any]:
    """
    Intraday Support & Resistance (same-day levels: 5m/15m/1h pivots + VWAP + PDH/PDL + Asian Range).
    """
    intra_atr = max(atr_1h or 0.0, atr_tf * 1.8, current_price * 0.0018)
    tol = max(intra_atr * 0.35, current_price * 0.0010)
    min_gap = max(intra_atr * 0.60, current_price * 0.0018)

    tf_highs, tf_lows = _find_pivot_levels(candles[-140:], window=2)
    h1_highs, h1_lows = _find_pivot_levels(anchor_1h_candles[-72:], window=2) if len(anchor_1h_candles) >= 12 else ([], [])

    key_refs = [
        intraday_ctx.get("vwap"),
        intraday_ctx.get("pdh"),
        intraday_ctx.get("pdl"),
        intraday_ctx.get("day_high"),
        intraday_ctx.get("day_low"),
        intraday_ctx.get("asia_high"),
        intraday_ctx.get("asia_low"),
        ema21,
        ema50,
    ]
    extra_res = [p for p in key_refs if p is not None and p > current_price * 1.0008]
    extra_sup = [p for p in key_refs if p is not None and p < current_price * 0.9992]

    all_res_raw = [p for p in (tf_highs + h1_highs + extra_res) if p > current_price * 1.0008]
    all_sup_raw = [p for p in (tf_lows + h1_lows + extra_sup) if p < current_price * 0.9992]

    res_clusters = sorted(_cluster_levels(all_res_raw, tol), key=lambda x: x["price"])
    sup_clusters = sorted(_cluster_levels(all_sup_raw, tol), key=lambda x: x["price"], reverse=True)

    return _finalize_sr_zones(
        res_clusters, sup_clusters, current_price, tol, min_gap,
        fallback_step=max(intra_atr * 1.25, current_price * 0.0032),
        res_labels=[
            ("R1", "Intraday Immediate Resistance"),
            ("R2", "Session / PDH Resistance"),
            ("R3", "Intraday Extended Ceiling"),
        ],
        sup_labels=[
            ("S1", "Intraday Immediate Support"),
            ("S2", "Session / PDL Support"),
            ("S3", "Intraday Extended Floor"),
        ],
    )


def _finalize_sr_zones(
    res_clusters: List[Dict[str, Any]],
    sup_clusters: List[Dict[str, Any]],
    current_price: float,
    tol: float,
    min_gap: float,
    fallback_step: float,
    res_labels: List[Tuple[str, str]],
    sup_labels: List[Tuple[str, str]],
) -> Dict[str, Any]:
    picked_res: List[Dict[str, Any]] = []
    for c in res_clusters:
        if not picked_res or (c["price"] - picked_res[-1]["price"]) >= min_gap:
            picked_res.append(c)
        if len(picked_res) == 3:
            break
    while len(picked_res) < 3:
        last_p = picked_res[-1]["price"] if picked_res else current_price
        picked_res.append({"price": last_p + fallback_step, "touches": 1})

    picked_sup: List[Dict[str, Any]] = []
    for c in sup_clusters:
        if not picked_sup or (picked_sup[-1]["price"] - c["price"]) >= min_gap:
            picked_sup.append(c)
        if len(picked_sup) == 3:
            break
    while len(picked_sup) < 3:
        last_p = picked_sup[-1]["price"] if picked_sup else current_price
        picked_sup.append({"price": max(0.0001, last_p - fallback_step), "touches": 1})

    resistances = []
    for idx, item in enumerate(picked_res):
        code, label = res_labels[idx]
        p = item["price"]
        dist_pct = ((p - current_price) / current_price) * 100
        resistances.append({
            "code": code,
            "label": label,
            "price": _r(p, current_price),
            "zone_low": _r(p - tol * 0.35, current_price),
            "zone_high": _r(p + tol * 0.35, current_price),
            "distance_pct": round(dist_pct, 2),
            "strength": "STRONG" if item["touches"] >= 3 else ("MODERATE" if item["touches"] == 2 else "KEY"),
        })

    supports = []
    for idx, item in enumerate(picked_sup):
        code, label = sup_labels[idx]
        p = item["price"]
        dist_pct = ((current_price - p) / current_price) * 100
        supports.append({
            "code": code,
            "label": label,
            "price": _r(p, current_price),
            "zone_low": _r(p - tol * 0.35, current_price),
            "zone_high": _r(p + tol * 0.35, current_price),
            "distance_pct": round(dist_pct, 2),
            "strength": "STRONG" if item["touches"] >= 3 else ("MODERATE" if item["touches"] == 2 else "KEY"),
        })

    return {"resistances": resistances, "supports": supports}


def analyze_market(
    symbol: str,
    exchange: str,
    market: str,
    timeframe: str,
    candles: List[Dict[str, Any]],
    daily_candles: List[Dict[str, Any]],
    tickers: Dict[str, Any],
    macro: Dict[str, Any],
    news: Dict[str, Any],
    mode: str = "swing",
    anchor_1h_candles: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    if not candles:
        return {"error": f"No candle data available for {symbol} on {exchange} ({market})."}

    is_intraday = (mode == "intraday")
    is_gold = symbol.upper() in ("GOLD", "XAUUSD", "PAXGUSDT", "XAUTUSDT", "GC=F")
    closes = [c["close"] for c in candles]
    vols = [c["volume"] for c in candles]
    current_price = closes[-1]

    anchor_1h = anchor_1h_candles if anchor_1h_candles else candles

    # Active TF indicators
    e9_arr = ema_series(closes, 9)
    e20_arr = ema_series(closes, 20)
    e21_arr = ema_series(closes, 21)
    e50_arr = ema_series(closes, 50)
    e200_arr = ema_series(closes, 200)
    vwap_arr = compute_vwap_series(candles)

    ema9 = e9_arr[-1]
    ema20 = e20_arr[-1]
    ema21 = e21_arr[-1]
    ema50 = e50_arr[-1]
    ema200 = e200_arr[-1]
    vwap_val = vwap_arr[-1] if vwap_arr else None

    rsi_arr = rsi_series(closes, 14)
    macd_arr = macd_series(closes)
    stoch_arr = stoch_rsi_series(closes, 14, 14, 3, 3)
    vp = volume_profile_calc(candles, num_bins=24)

    rsi_val = rsi_arr[-1] if rsi_arr else None
    macd_val = {
        "macd": macd_arr["macd"][-1] if macd_arr["macd"] else None,
        "signal": macd_arr["signal"][-1] if macd_arr["signal"] else None,
        "histogram": macd_arr["histogram"][-1] if macd_arr["histogram"] else None,
    }
    stoch_k = stoch_arr["latest_k"]
    stoch_d = stoch_arr["latest_d"]
    atr_val = atr_calc(candles, 14) or (current_price * (0.0014 if is_intraday else 0.008))
    bb = bollinger_calc(closes, 20, 2.0)

    vol_sma20 = sum(vols[-20:]) / min(len(vols), 20) if vols else 0
    vol_ratio = round((vols[-1] / vol_sma20), 2) if vol_sma20 > 0 else 1.0

    # 1H Anchor indicators (key for Intraday Mode)
    h1_closes = [c["close"] for c in anchor_1h]
    ema20_1h = ema_series(h1_closes, 20)[-1] if len(h1_closes) >= 20 else ema20
    ema50_1h = ema_series(h1_closes, 50)[-1] if len(h1_closes) >= 50 else ema50
    rsi_1h = rsi_calc(h1_closes, 14) if len(h1_closes) >= 15 else rsi_val
    atr_1h = atr_calc(anchor_1h, 14) if len(anchor_1h) >= 15 else atr_val

    # Daily Anchor indicators (key for Swing Mode & PDH/PDL)
    d_closes = [c["close"] for c in daily_candles] if daily_candles else closes
    ema20_d = ema_series(d_closes, 20)[-1] if len(d_closes) >= 20 else ema20
    ema50_d = ema_series(d_closes, 50)[-1] if len(d_closes) >= 50 else ema50
    ema200_d = ema_series(d_closes, 200)[-1] if len(d_closes) >= 200 else ema200
    rsi_d = rsi_calc(d_closes, 14) if len(d_closes) >= 15 else rsi_val
    daily_atr = atr_calc(daily_candles, 14) if len(daily_candles) >= 15 else atr_val

    intraday_ctx = compute_intraday_context(
        candles=candles,
        anchor_1h_candles=anchor_1h,
        daily_candles=daily_candles,
        current_price=current_price,
        vwap_val=vwap_val,
    )

    # Support & Resistance (Mode-aware)
    if is_intraday:
        sr = detect_intraday_support_resistance(
            candles=candles,
            anchor_1h_candles=anchor_1h,
            current_price=current_price,
            atr_tf=atr_val,
            atr_1h=atr_1h or atr_val,
            intraday_ctx=intraday_ctx,
            ema21=ema21,
            ema50=ema50,
        )
    else:
        sr = detect_support_resistance(
            candles=candles,
            daily_candles=daily_candles,
            current_price=current_price,
            atr_val=atr_val,
            daily_atr=daily_atr or atr_val,
            ema20_d=ema20_d,
            ema50_d=ema50_d,
            ema200_d=ema200_d,
        )

    res_list = sr["resistances"]
    sup_list = sr["supports"]
    r1, r2, r3 = res_list[0]["price"], res_list[1]["price"], res_list[2]["price"]
    s1, s2, s3 = sup_list[0]["price"], sup_list[1]["price"], sup_list[2]["price"]

    # --- MULTI-FACTOR COMPOSITE SCORING (-100 to +100) ---
    funding_rate = None
    for k in ("binance_futures", "bybit_futures", "bybit_xaut_futures"):
        t = tickers.get(k)
        if t and t.get("funding_rate") is not None:
            funding_rate = t["funding_rate"]
            break

    if is_gold:
        macro_deriv_score = float(macro.get("macro_score", 0.0))
    else:
        btc_chg = (macro.get("btc_context") or {}).get("change24h_pct", 0.0)
        macro_deriv_score = max(-60.0, min(60.0, btc_chg * 12.0))

    if funding_rate is not None:
        if funding_rate > 0.0005:
            macro_deriv_score -= 20
        elif funding_rate < -0.0003:
            macro_deriv_score += 20
    macro_deriv_score = max(-100.0, min(100.0, macro_deriv_score))

    news_score = float(news.get("sentiment_score", 0.0))

    if is_intraday:
        # Intraday Technical Trend (45%): EMA 9/21/50 + VWAP + 1H Anchor
        tech_score = 0.0
        if ema9 and ema21:
            tech_score += 20 if current_price > ema9 > ema21 else (-20 if current_price < ema9 < ema21 else (8 if current_price > ema21 else -8))
        if ema50:
            tech_score += 18 if current_price > ema50 else -18
        if vwap_val:
            tech_score += 22 if current_price > vwap_val else -22
        if ema20_1h and ema50_1h:
            if current_price > ema20_1h > ema50_1h:
                tech_score += 40
            elif current_price < ema20_1h < ema50_1h:
                tech_score -= 40
            else:
                tech_score += 15 if current_price > ema20_1h else -15
        tech_score = max(-100.0, min(100.0, tech_score))

        # Intraday / 15m Scalping Momentum (25%): Fast RSI + MACD + Stoch RSI + 1H RSI
        mom_score = 0.0
        if rsi_val is not None:
            if rsi_val >= 56:
                mom_score += 32
            elif rsi_val >= 50:
                mom_score += 12
            elif rsi_val <= 44:
                mom_score -= 32
            else:
                mom_score -= 12
        if macd_val["histogram"] is not None:
            mom_score += 28 if macd_val["histogram"] > 0 else -28
        if stoch_k is not None and stoch_d is not None:
            if stoch_k > stoch_d and stoch_k < 80:
                mom_score += 24
            elif stoch_k < stoch_d and stoch_k > 20:
                mom_score -= 24
            elif stoch_k <= 20:
                mom_score += 14
            elif stoch_k >= 80:
                mom_score -= 14
        if rsi_1h is not None:
            mom_score += 16 if rsi_1h >= 52 else (-16 if rsi_1h <= 48 else 0)
        mom_score = max(-100.0, min(100.0, mom_score))

        weights = {"technical": 0.45, "momentum": 0.25, "macro_derivatives": 0.15, "news_sentiment": 0.15}
        composite = (
            tech_score * 0.45
            + mom_score * 0.25
            + macro_deriv_score * 0.15
            + news_score * 0.15
        )
    else:
        # Swing Technical Trend (40%): TF EMA 20/50/200 + Daily EMA 20/50/200
        tech_score = 0.0
        if ema20:
            tech_score += 20 if current_price > ema20 else -20
        if ema50:
            tech_score += 20 if current_price > ema50 else -20
        if ema200:
            tech_score += 15 if current_price > ema200 else -15
        if ema20_d and ema50_d:
            if current_price > ema20_d > ema50_d:
                tech_score += 30
            elif current_price < ema20_d < ema50_d:
                tech_score -= 30
            else:
                tech_score += 10 if current_price > ema20_d else -10
        if ema200_d:
            tech_score += 15 if current_price > ema200_d else -15
        tech_score = max(-100.0, min(100.0, tech_score))

        # Swing Momentum (20%)
        mom_score = 0.0
        if rsi_val is not None:
            if rsi_val >= 58:
                mom_score += 45
            elif rsi_val >= 50:
                mom_score += 15
            elif rsi_val <= 42:
                mom_score -= 45
            else:
                mom_score -= 15
        if macd_val["histogram"] is not None:
            mom_score += 35 if macd_val["histogram"] > 0 else -35
        if rsi_d is not None:
            mom_score += 20 if rsi_d >= 52 else (-20 if rsi_d <= 48 else 0)
        mom_score = max(-100.0, min(100.0, mom_score))

        weights = {"technical": 0.40, "momentum": 0.20, "macro_derivatives": 0.20, "news_sentiment": 0.20}
        composite = (
            tech_score * 0.40
            + mom_score * 0.20
            + macro_deriv_score * 0.20
            + news_score * 0.20
        )

    composite = round(max(-100.0, min(100.0, composite)), 1)

    if composite <= -18:
        bias = "BEARISH"
        action_summary = (
            "INTRADAY SELL BIAS (Short Bounces at Intraday R1 / VWAP)"
            if is_intraday
            else "SELL / SHORT BIAS (Sell Rallies into Resistance)"
        )
    elif composite >= 18:
        bias = "BULLISH"
        action_summary = (
            "INTRADAY BUY BIAS (Long Pullbacks at Intraday S1 / VWAP)"
            if is_intraday
            else "BUY / LONG BIAS (Buy Pullbacks to Support)"
        )
    else:
        bias = "NEUTRAL"
        action_summary = (
            "INTRADAY RANGE (Scalp S1–R1 Extremes or Wait for Session Break)"
            if is_intraday
            else "NEUTRAL / RANGE (Trade Extremes or Wait for Breakout)"
        )

    confidence = int(min(94, max(45, round(50 + abs(composite) * 0.45))))

    # --- PROJECTED HIGH PRICE IT CAN TOUCH ---
    if is_intraday:
        projected_highs = {
            "immediate_high": {
                "price": _r(r1, current_price),
                "label": "Intraday Bounce Cap (R1)",
                "note": f"Nearest intraday supply zone ({res_list[0]['zone_low']}–{res_list[0]['zone_high']}). First ceiling for same-day scalps.",
            },
            "stretch_high": {
                "price": _r(r2, current_price),
                "label": "Session Expansion / PDH High (R2)",
                "note": f"Reachable during London or NY volatility burst / liquidity sweep above {r1}.",
            },
            "breakout_high": {
                "price": _r(r3, current_price),
                "label": "Max Same-Day Breakout Target (R3)",
                "note": f"Requires confirmed 1H candle close above {r2} with strong session volume.",
            },
        }
    else:
        stretch_anchor = max(r2, (daily_candles[-14:] and max(c["high"] for c in daily_candles[-14:])) or r2)
        if stretch_anchor > r3:
            stretch_anchor = (r2 + r3) / 2.0
        projected_highs = {
            "immediate_high": {
                "price": _r(r1, current_price),
                "label": "Likely Short-Term Bounce Cap",
                "note": (
                    f"Primary resistance zone ({res_list[0]['zone_low']}–{res_list[0]['zone_high']}). "
                    + ("Strong DXY/bearish news likely caps bounces here." if composite < -15 else "First upside profit-taking hurdle.")
                ),
            },
            "stretch_high": {
                "price": _r(stretch_anchor, current_price),
                "label": "Stretch / Liquidity Wick High",
                "note": f"Reachable on a volatility spike, soft US inflation print, or DXY dip before sellers defend {res_list[1]['code']}.",
            },
            "breakout_high": {
                "price": _r(r3, current_price),
                "label": "Major Bullish Breakout Ceiling",
                "note": f"Only activated if price prints confirmed Daily closes above {_r(r2, current_price)}.",
            },
        }

    # --- SUGGESTED TRADE PLANS (15m FAST SCALPING vs MULTI-DAY SWING) ---
    if is_intraday:
        # Fast-hitting 15m/5m/1m scalping parameters — tight entry near live price & quick TPs!
        scalp_atr = max(atr_val, current_price * 0.0009)
        sl_buffer = max(scalp_atr * 1.25, current_price * 0.0011)
        min_risk = max(scalp_atr * 0.9, current_price * 0.0009)
        confirm_tf = "1m/5m" if timeframe in ("1m", "5m") else "5m/15m"
        inv_tf = "15m"
        mode_tag = f"15m Scalp ({timeframe.upper()})" if timeframe == "15m" else f"Scalp ({timeframe.upper()})"
    else:
        swing_atr = max(daily_atr or atr_val, current_price * 0.008)
        sl_buffer = max(atr_val * 1.4, swing_atr * 0.55)
        min_risk = current_price * 0.003
        confirm_tf = "1H/4H"
        inv_tf = "Daily"
        mode_tag = "Swing (Multi-Day)"

    if bias == "BEARISH" or (bias == "NEUTRAL" and composite < 0):
        if is_intraday:
            # Keep scalp entry close to live price (micro pullback toward EMA9/21/VWAP/R1, capped at 0.85*ATR)
            anchor_sell = min(r1, current_price + scalp_atr * 0.65)
            entry_low = _r(max(current_price, anchor_sell - scalp_atr * 0.25), current_price)
            entry_high = _r(anchor_sell + scalp_atr * 0.20, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(entry_mid + sl_buffer, current_price)
            risk = max(sl_price - entry_mid, min_risk)
            tp1 = _r(entry_mid - risk * 1.15, current_price)
            tp2 = _r(entry_mid - risk * 1.95, current_price)
            tp3 = _r(entry_mid - risk * 2.85, current_price)
        else:
            entry_low = _r(r1 - sl_buffer * 0.30, current_price)
            entry_high = _r(r1 + sl_buffer * 0.25, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(max(entry_high + sl_buffer * 0.85, r1 + sl_buffer), current_price)
            risk = max(sl_price - entry_mid, min_risk)

            tp1 = _r(min(s1, entry_mid - risk * 1.25), current_price)
            tp2 = _r(min(s2, entry_mid - risk * 2.1), current_price)
            tp3 = _r(min(s3, entry_mid - risk * 3.1), current_price)
            if tp2 >= tp1:
                tp2 = _r(entry_mid - risk * 2.15, current_price)
            if tp3 >= tp2:
                tp3 = _r(entry_mid - risk * 3.2, current_price)

        primary_plan = {
            "title": f"{mode_tag}: Fast Scalp Sell (Quick TPs)" if is_intraday else f"{mode_tag}: Sell / Short on Rally into R1",
            "side": "SELL",
            "market_fit": f"{mode_tag} · Fast Execution (15m Scalping)" if is_intraday else f"{mode_tag} · Futures Short / Forex Sell",
            "entry_zone": [entry_low, entry_high],
            "entry_mid": entry_mid,
            "stop_loss": sl_price,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "rr_tp1": round((entry_mid - tp1) / risk, 2),
            "rr_tp2": round((entry_mid - tp2) / risk, 2),
            "rr_tp3": round((entry_mid - tp3) / risk, 2),
            "invalidation": f"{inv_tf} candle close above {sl_price} invalidates this scalp short.",
            "trigger": (
                f"Enter on {confirm_tf} bearish rejection / Stoch RSI cross down near {entry_mid} (fast TP1 within 1–3 candles)."
                if is_intraday
                else f"Wait for a {confirm_tf} bearish rejection wick or engulfing candle inside the Entry Zone."
            ),
        }

        bd_entry = _r((current_price - scalp_atr * 0.35) if is_intraday else (s1 - sl_buffer * 0.15), current_price)
        bd_sl = _r(bd_entry + sl_buffer, current_price)
        bd_risk = max(bd_sl - bd_entry, min_risk)
        bd_tp1 = _r(bd_entry - bd_risk * (1.15 if is_intraday else 1.3), current_price)
        bd_tp2 = _r(bd_entry - bd_risk * (1.95 if is_intraday else 2.2), current_price)
        bd_tp3 = _r(bd_entry - bd_risk * (2.85 if is_intraday else 3.1), current_price)

        alt_plan = {
            "title": f"{mode_tag}: Breakdown Scalp Below Support",
            "side": "SELL",
            "market_fit": f"{mode_tag} · Momentum Breakdown Short",
            "entry_zone": [_r(bd_entry - sl_buffer * 0.15, current_price), bd_entry],
            "entry_mid": bd_entry,
            "stop_loss": bd_sl,
            "tp1": bd_tp1,
            "tp2": bd_tp2,
            "tp3": bd_tp3,
            "rr_tp1": round((bd_entry - bd_tp1) / bd_risk, 2),
            "rr_tp2": round((bd_entry - bd_tp2) / bd_risk, 2),
            "rr_tp3": round((bd_entry - bd_tp3) / bd_risk, 2),
            "invalidation": f"Fast reclaim back above {bd_sl} flags a stop-hunt fakeout.",
            "trigger": f"Enter after a confirmed {'5m/15m' if is_intraday else '4H'} candle closes below {bd_entry}.",
        }
    else:
        if is_intraday:
            anchor_buy = max(s1, current_price - scalp_atr * 0.65)
            entry_high = _r(min(current_price, anchor_buy + scalp_atr * 0.25), current_price)
            entry_low = _r(anchor_buy - scalp_atr * 0.20, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(entry_mid - sl_buffer, current_price)
            risk = max(entry_mid - sl_price, min_risk)
            tp1 = _r(entry_mid + risk * 1.15, current_price)
            tp2 = _r(entry_mid + risk * 1.95, current_price)
            tp3 = _r(entry_mid + risk * 2.85, current_price)
        else:
            entry_low = _r(s1 - sl_buffer * 0.25, current_price)
            entry_high = _r(s1 + sl_buffer * 0.30, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(min(entry_low - sl_buffer * 0.85, s1 - sl_buffer), current_price)
            risk = max(entry_mid - sl_price, min_risk)

            tp1 = _r(max(r1, entry_mid + risk * 1.3), current_price)
            tp2 = _r(max(r2, entry_mid + risk * 2.15), current_price)
            tp3 = _r(max(r3, entry_mid + risk * 3.15), current_price)
            if tp2 <= tp1:
                tp2 = _r(entry_mid + risk * 2.15, current_price)
            if tp3 <= tp2:
                tp3 = _r(entry_mid + risk * 3.2, current_price)

        primary_plan = {
            "title": f"{mode_tag}: Fast Scalp Buy (Quick TPs)" if is_intraday else f"{mode_tag}: Buy / Long on Pullback to S1",
            "side": "BUY",
            "market_fit": f"{mode_tag} · Fast Execution (15m Scalping)" if is_intraday else f"{mode_tag} · Spot & Futures Long",
            "entry_zone": [entry_low, entry_high],
            "entry_mid": entry_mid,
            "stop_loss": sl_price,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "rr_tp1": round((tp1 - entry_mid) / risk, 2),
            "rr_tp2": round((tp2 - entry_mid) / risk, 2),
            "rr_tp3": round((tp3 - entry_mid) / risk, 2),
            "invalidation": f"{inv_tf} candle close below {sl_price} invalidates this scalp long.",
            "trigger": (
                f"Enter on {confirm_tf} bullish bounce / Stoch RSI cross up near {entry_mid} (fast TP1 within 1–3 candles)."
                if is_intraday
                else f"Wait for a {confirm_tf} bullish hammer or rejection wick inside the Support Zone."
            ),
        }

        bo_entry = _r((current_price + scalp_atr * 0.35) if is_intraday else (r1 + sl_buffer * 0.15), current_price)
        bo_sl = _r(bo_entry - sl_buffer, current_price)
        bo_risk = max(bo_entry - bo_sl, min_risk)
        bo_tp1 = _r(bo_entry + bo_risk * (1.15 if is_intraday else 1.35), current_price)
        bo_tp2 = _r(bo_entry + bo_risk * (1.95 if is_intraday else 2.25), current_price)
        bo_tp3 = _r(bo_entry + bo_risk * (2.85 if is_intraday else 3.2), current_price)

        alt_plan = {
            "title": f"{mode_tag}: Breakout Scalp Above Resistance",
            "side": "BUY",
            "market_fit": f"{mode_tag} · Momentum Breakout Long",
            "entry_zone": [bo_entry, _r(bo_entry + sl_buffer * 0.15, current_price)],
            "entry_mid": bo_entry,
            "stop_loss": bo_sl,
            "tp1": bo_tp1,
            "tp2": bo_tp2,
            "tp3": bo_tp3,
            "rr_tp1": round((bo_tp1 - bo_entry) / bo_risk, 2),
            "rr_tp2": round((bo_tp2 - bo_entry) / bo_risk, 2),
            "rr_tp3": round((bo_tp3 - bo_entry) / bo_risk, 2),
            "invalidation": f"Drop back below {bo_sl} signals a bull trap.",
            "trigger": f"Enter after a high-volume {'5m/15m' if is_intraday else '4H'} candle closes above {bo_entry}.",
        }

    # Build chart overlays & sub-pane indicator series aligned with candle timestamps
    visible_offset = max(0, len(candles) - 180)
    chart_emas = {
        "ema20": [{"time": candles[i]["time"], "value": _r(e20_arr[i], current_price)} for i in range(visible_offset, len(candles)) if e20_arr[i] is not None],
        "ema50": [{"time": candles[i]["time"], "value": _r(e50_arr[i], current_price)} for i in range(visible_offset, len(candles)) if e50_arr[i] is not None],
        "ema200": [{"time": candles[i]["time"], "value": _r(e200_arr[i], current_price)} for i in range(visible_offset, len(candles)) if e200_arr[i] is not None],
        "vwap": [{"time": candles[i]["time"], "value": _r(vwap_arr[i], current_price)} for i in range(visible_offset, len(candles)) if vwap_arr[i] is not None],
    }

    chart_indicators = {
        "rsi": [{"time": candles[i]["time"], "value": rsi_arr[i]} for i in range(visible_offset, len(candles)) if rsi_arr[i] is not None],
        "macd": {
            "macd": [{"time": candles[i]["time"], "value": macd_arr["macd"][i]} for i in range(visible_offset, len(candles)) if macd_arr["macd"][i] is not None],
            "signal": [{"time": candles[i]["time"], "value": macd_arr["signal"][i]} for i in range(visible_offset, len(candles)) if macd_arr["signal"][i] is not None],
            "histogram": [
                {
                    "time": candles[i]["time"],
                    "value": macd_arr["histogram"][i],
                    "color": "rgba(16, 185, 129, 0.72)" if macd_arr["histogram"][i] >= 0 else "rgba(239, 68, 68, 0.72)",
                }
                for i in range(visible_offset, len(candles))
                if macd_arr["histogram"][i] is not None
            ],
        },
        "stoch_rsi": {
            "k": [{"time": candles[i]["time"], "value": stoch_arr["k"][i]} for i in range(visible_offset, len(candles)) if stoch_arr["k"][i] is not None],
            "d": [{"time": candles[i]["time"], "value": stoch_arr["d"][i]} for i in range(visible_offset, len(candles)) if stoch_arr["d"][i] is not None],
        },
        "volume_profile": vp,
    }

    reasons = []
    if is_intraday:
        reasons.append(f"Session: {intraday_ctx['session']['session_name']} ({intraday_ctx['session']['quality']}) — {intraday_ctx['session']['advice']}")
        if vwap_val:
            reasons.append(f"Intraday VWAP: Price ({_r(current_price, current_price)}) is {intraday_ctx['vwap_bias']} ({_r(vwap_val, current_price)}).")
        if ema20_1h and ema50_1h:
            pos1h = "above" if current_price > ema20_1h else "below"
            reasons.append(f"1H Intraday Anchor: Price trades {pos1h} 1H EMA20 ({_r(ema20_1h, current_price)}) & EMA50 ({_r(ema50_1h, current_price)}).")
        if rsi_val is not None:
            reasons.append(f"Fast Momentum: {timeframe.upper()} RSI(14) at {rsi_val} (1H RSI: {rsi_1h}) · MACD Hist: {macd_val['histogram']}.")
    else:
        if ema20_d and ema50_d:
            pos = "below" if current_price < ema20_d else "above"
            reasons.append(f"Daily Trend: Price ({_r(current_price, current_price)}) trades {pos} Daily EMA20 ({_r(ema20_d, current_price)}) & EMA50 ({_r(ema50_d, current_price)}).")
        if rsi_val is not None:
            reasons.append(f"Momentum: {timeframe.upper()} RSI(14) at {rsi_val} (Daily RSI: {rsi_d}) with MACD histogram {macd_val['histogram']}.")
        if is_gold and macro.get("notes"):
            reasons.extend(macro["notes"][:2])

    if news.get("counts", {}).get("total", 0) > 0:
        c = news["counts"]
        reasons.append(
            f"Public News Sentiment is {news['sentiment_label']} ({news['sentiment_score']:+.1f}): "
            f"{c['bearish']} bearish vs {c['bullish']} bullish headlines ({c['high_impact']} high-impact)."
        )

    # Visual Chart Patterns (Head & Shoulders, Double Top/Bottom, Wedges/Channels, BOS/CHoCH, Projection Path)
    pattern_data = detect_chart_patterns_and_structure(
        candles=candles,
        current_price=current_price,
        bias=bias,
        primary_plan=primary_plan,
        is_intraday=is_intraday,
    )

    # Template-style Dual-Scenario Market Outlook Report + Post-TP Lifecycle
    spot_gold_p = (macro.get("spot_gold") or {}).get("price") if is_gold else None
    outlook_report = build_market_outlook_report(
        symbol=symbol.upper(),
        is_gold=is_gold,
        mode=mode,
        timeframe=timeframe,
        current_price=current_price,
        spot_gold_price=spot_gold_p,
        bias=bias,
        sr=sr,
        pattern_data=pattern_data,
        macro=macro,
        news=news,
    )

    return {
        "symbol": symbol.upper(),
        "is_gold": is_gold,
        "mode": mode,
        "exchange": exchange,
        "market": market,
        "timeframe": timeframe,
        "current_price": _r(current_price, current_price),
        "price_decimals": _decimals_for_price(current_price),
        "indicators": {
            "ema9": _r(ema9, current_price),
            "ema20": _r(ema20, current_price),
            "ema21": _r(ema21, current_price),
            "ema50": _r(ema50, current_price),
            "ema200": _r(ema200, current_price),
            "vwap": _r(vwap_val, current_price),
            "h1_ema20": _r(ema20_1h, current_price),
            "h1_ema50": _r(ema50_1h, current_price),
            "h1_rsi14": rsi_1h,
            "h1_atr14": _r(atr_1h, current_price),
            "daily_ema20": _r(ema20_d, current_price),
            "daily_ema50": _r(ema50_d, current_price),
            "daily_ema200": _r(ema200_d, current_price),
            "rsi14": rsi_val,
            "daily_rsi14": rsi_d,
            "stoch_rsi_k": stoch_k,
            "stoch_rsi_d": stoch_d,
            "vp_poc": vp.get("poc"),
            "vp_vah": vp.get("vah"),
            "vp_val": vp.get("val"),
            "macd": macd_val,
            "atr14": _r(atr_val, current_price),
            "daily_atr14": _r(daily_atr, current_price),
            "bollinger": {k: _r(v, current_price) for k, v in bb.items()},
            "volume_ratio": vol_ratio,
        },
        "intraday": intraday_ctx,
        "scores": {
            "composite": composite,
            "bias": bias,
            "confidence": confidence,
            "action_summary": action_summary,
            "weights": weights,
            "breakdown": {
                "technical": round(tech_score, 1),
                "momentum": round(mom_score, 1),
                "macro_derivatives": round(macro_deriv_score, 1),
                "news_sentiment": round(news_score, 1),
            },
        },
        "support_resistance": sr,
        "projected_highs": projected_highs,
        "plans": {
            "primary": primary_plan,
            "alternative": alt_plan,
        },
        "patterns": pattern_data,
        "outlook_report": outlook_report,
        "reasons": reasons,
        "candles": candles[-180:],
        "chart_emas": chart_emas,
        "chart_indicators": chart_indicators,
    }


def evaluate_custom_entry(
    analysis: Dict[str, Any],
    side: str,
    entry_price: float,
    market: str = "futures",
    account_size: float = 1000.0,
    risk_pct: float = 1.5,
    leverage: float = 5.0,
) -> Dict[str, Any]:
    """
    Mode-aware (Swing or Intraday) Custom Entry SL/TP & Risk Calculator.
    """
    side = side.upper()
    if side not in ("BUY", "SELL"):
        return {"error": "Side must be BUY or SELL."}
    if entry_price <= 0:
        return {"error": "Entry price must be greater than 0."}

    mode = analysis.get("mode", "swing")
    is_intraday = (mode == "intraday")
    cur = analysis["current_price"]
    ind = analysis["indicators"]

    if is_intraday:
        atr_tf = ind.get("atr14") or (cur * 0.0014)
        buf = max(atr_tf * 1.25, cur * 0.0011)
        min_risk = max(atr_tf * 0.9, cur * 0.0009)
    else:
        atr_tf = ind.get("atr14") or (cur * 0.008)
        atr_d = ind.get("daily_atr14") or atr_tf
        buf = max(atr_tf * 1.4, atr_d * 0.5, cur * 0.006)
        min_risk = cur * 0.002

    res_prices = [r["price"] for r in analysis["support_resistance"]["resistances"]]
    sup_prices = [s["price"] for s in analysis["support_resistance"]["supports"]]
    bias = analysis["scores"]["bias"]
    warnings: List[str] = []

    if is_intraday and analysis.get("intraday", {}).get("session", {}).get("is_weekend"):
        warnings.append("Weekend Liquidity Notice: Forex Gold is closed; intraday PAXG/XAUT moves are tighter until Sunday 22:00 UTC.")

    if side == "SELL":
        if market == "spot":
            warnings.append("Spot market is Long-only (selling in Spot closes an existing holding). Use Futures for Short positions.")
        above_res = [p for p in res_prices if p > entry_price]
        if above_res and (above_res[0] - entry_price) <= buf * 2.2:
            sl = max(above_res[0] + buf * 0.75, entry_price + buf * 1.05)
        else:
            sl = entry_price + buf * 1.15
        sl = _r(sl, cur)
        risk_dist = max(sl - entry_price, min_risk)

        below_sup = [p for p in sup_prices if p < entry_price]
        tp1_cand = below_sup[0] if below_sup and (entry_price - below_sup[0]) >= risk_dist * 0.9 else (entry_price - risk_dist * 1.5)
        tp2_cand = below_sup[1] if len(below_sup) > 1 and (entry_price - below_sup[1]) >= risk_dist * 1.8 else (entry_price - risk_dist * 2.4)
        tp3_cand = below_sup[2] if len(below_sup) > 2 and (entry_price - below_sup[2]) >= risk_dist * 2.6 else (entry_price - risk_dist * 3.3)

        tp1 = _r(min(tp1_cand, entry_price - risk_dist * 1.2), cur)
        tp2 = _r(min(tp2_cand, tp1 - risk_dist * 0.8), cur)
        tp3 = _r(min(tp3_cand, tp2 - risk_dist * 0.9), cur)

        if below_sup and (entry_price - below_sup[0]) < buf * 0.55:
            warnings.append(f"Caution: Your Sell price ({_r(entry_price, cur)}) is very close to Support ({below_sup[0]}). Risk of bounce/squeeze is elevated.")
        if bias == "BULLISH":
            warnings.append("Counter-Trend Warning: Current composite bias is BULLISH. Keep size small or wait for structure break.")
    else:
        below_sup = [p for p in sup_prices if p < entry_price]
        if below_sup and (entry_price - below_sup[0]) <= buf * 2.2:
            sl = min(below_sup[0] - buf * 0.75, entry_price - buf * 1.05)
        else:
            sl = entry_price - buf * 1.15
        sl = _r(max(0.0001, sl), cur)
        risk_dist = max(entry_price - sl, min_risk)

        above_res = [p for p in res_prices if p > entry_price]
        tp1_cand = above_res[0] if above_res and (above_res[0] - entry_price) >= risk_dist * 0.9 else (entry_price + risk_dist * 1.5)
        tp2_cand = above_res[1] if len(above_res) > 1 and (above_res[1] - entry_price) >= risk_dist * 1.8 else (entry_price + risk_dist * 2.4)
        tp3_cand = above_res[2] if len(above_res) > 2 and (above_res[2] - entry_price) >= risk_dist * 2.6 else (entry_price + risk_dist * 3.3)

        tp1 = _r(max(tp1_cand, entry_price + risk_dist * 1.2), cur)
        tp2 = _r(max(tp2_cand, tp1 + risk_dist * 0.8), cur)
        tp3 = _r(max(tp3_cand, tp2 + risk_dist * 0.9), cur)

        if above_res and (above_res[0] - entry_price) < buf * 0.55:
            warnings.append(f"Caution: Your Buy price ({_r(entry_price, cur)}) sits directly below Resistance ({above_res[0]}). Upside room to R1 is tight.")
        if bias == "BEARISH":
            warnings.append("Counter-Trend Warning: Current composite bias is BEARISH. Buying against trend requires strict SL discipline.")

    sl_pct = (risk_dist / entry_price) * 100.0
    rr1 = round(abs(tp1 - entry_price) / risk_dist, 2)
    rr2 = round(abs(tp2 - entry_price) / risk_dist, 2)
    rr3 = round(abs(tp3 - entry_price) / risk_dist, 2)

    risk_usd = round(account_size * (risk_pct / 100.0), 2)
    qty = risk_usd / risk_dist
    notional_usd = round(qty * entry_price, 2)
    eff_lev = max(1.0, leverage) if market == "futures" else 1.0
    margin_required = round(notional_usd / eff_lev, 2)

    safe_max_leverage = max(1, min(20, int(60.0 / max(sl_pct, 0.4))))
    est_liq = None
    if market == "futures":
        liq_pct = (0.9 / eff_lev)
        est_liq = _r(entry_price * (1 + liq_pct) if side == "SELL" else entry_price * (1 - liq_pct), cur)
        if eff_lev > safe_max_leverage:
            warnings.append(f"Leverage Alert: {eff_lev}x is high for a {sl_pct:.2f}% SL distance. Safer max leverage is <= {safe_max_leverage}x.")

    aligned = (side == "SELL" and bias == "BEARISH") or (side == "BUY" and bias == "BULLISH")
    if aligned and len(warnings) == 0 and rr2 >= 2.0:
        grade = "A (High Conviction)"
    elif aligned and len(warnings) <= 1:
        grade = "B (Solid Setup)"
    elif bias == "NEUTRAL" and len(warnings) <= 1:
        grade = "B- (Range Setup)"
    else:
        grade = "C (Caution / Counter-Trend)"

    return {
        "mode": mode,
        "side": side,
        "market": market,
        "entry_price": _r(entry_price, cur),
        "current_price": cur,
        "distance_from_market_pct": round(((entry_price - cur) / cur) * 100.0, 2),
        "stop_loss": sl,
        "sl_distance_pct": round(sl_pct, 2),
        "tp1": tp1,
        "tp2": tp2,
        "tp3": tp3,
        "rr_tp1": rr1,
        "rr_tp2": rr2,
        "rr_tp3": rr3,
        "position_sizing": {
            "account_size": account_size,
            "risk_pct": risk_pct,
            "risk_usd": risk_usd,
            "units": round(qty, 4),
            "notional_usd": notional_usd,
            "leverage": eff_lev,
            "margin_required_usd": margin_required,
            "safe_max_leverage": safe_max_leverage,
            "est_liquidation_price": est_liq,
            "profit_at_tp1_usd": round(risk_usd * rr1, 2),
            "profit_at_tp2_usd": round(risk_usd * rr2, 2),
            "profit_at_tp3_usd": round(risk_usd * rr3, 2),
        },
        "grade": grade,
        "warnings": warnings,
    }
