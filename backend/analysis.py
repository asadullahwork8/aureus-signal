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
    _extract_pivots,
)
from backend.sniper_engine import (
    detect_candlestick_patterns,
    detect_supply_demand_and_fvg,
    detect_breakout_and_retest,
    evaluate_sniper_confluence,
    _best_outer_trendline,
    _calc_local_atr,
)
from backend.footprint_adaptive import (
    analyze_footprint_chart,
    diagnose_sl_failure,
    compute_sl_adaptation_profile,
)
from backend.institutional_study import (
    compute_luxalgo_vela_confluence,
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


def supertrend_calc(
    candles: List[Dict[str, Any]],
    period: int = 10,
    multiplier: float = 2.2,
) -> Dict[str, Any]:
    """
    ATR-based Supertrend (core directional engine behind GG-Shot style scalping systems).
    Returns full plotted series (up/down line segments), current trend (+1 bull / -1 bear),
    and current Supertrend trailing stop level.
    """
    n = len(candles)
    if n < period + 2:
        return {"series": [], "direction": 0, "level": None, "flipped_recently": False}

    trs = [candles[0]["high"] - candles[0]["low"]]
    for i in range(1, n):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))

    atrs: List[Optional[float]] = [None] * n
    val = sum(trs[:period]) / period
    atrs[period - 1] = val
    for i in range(period, n):
        val = (val * (period - 1) + trs[i]) / period
        atrs[i] = val

    upper_band: List[Optional[float]] = [None] * n
    lower_band: List[Optional[float]] = [None] * n
    st_dir: List[int] = [1] * n
    st_val: List[Optional[float]] = [None] * n

    for i in range(period - 1, n):
        atr_i = atrs[i] or 0.0
        hl2 = (candles[i]["high"] + candles[i]["low"]) / 2.0
        basic_u = hl2 + multiplier * atr_i
        basic_l = hl2 - multiplier * atr_i

        if i == period - 1 or upper_band[i - 1] is None:
            upper_band[i] = basic_u
            lower_band[i] = basic_l
            st_dir[i] = 1 if candles[i]["close"] >= hl2 else -1
        else:
            prev_u = upper_band[i - 1]
            prev_l = lower_band[i - 1]
            prev_c = candles[i - 1]["close"]
            upper_band[i] = basic_u if (basic_u < prev_u or prev_c > prev_u) else prev_u
            lower_band[i] = basic_l if (basic_l > prev_l or prev_c < prev_l) else prev_l

            prev_dir = st_dir[i - 1]
            if prev_dir == 1:
                st_dir[i] = -1 if candles[i]["close"] < lower_band[i] else 1
            else:
                st_dir[i] = 1 if candles[i]["close"] > upper_band[i] else -1

        st_val[i] = lower_band[i] if st_dir[i] == 1 else upper_band[i]

    cur_p = candles[-1]["close"]
    series = []
    for i in range(max(0, n - 180), n):
        if st_val[i] is not None:
            series.append({
                "time": candles[i]["time"],
                "value": _r(st_val[i], cur_p),
                "color": "#10b981" if st_dir[i] == 1 else "#ef4444",
                "direction": st_dir[i],
            })

    flipped_recently = any(st_dir[j] != st_dir[j - 1] for j in range(max(period, n - 4), n))
    return {
        "series": series,
        "direction": st_dir[-1],
        "level": _r(st_val[-1], cur_p),
        "flipped_recently": flipped_recently,
        "raw_dirs": st_dir,
        "raw_vals": st_val,
        "raw_atrs": atrs,
    }


def adx_series(candles: List[Dict[str, Any]], period: int = 14) -> List[Optional[float]]:
    """Wilder's ADX(14) trend-strength series (strictly causal, zero look-ahead) for chop filtering."""
    n = len(candles)
    if n < period + 2:
        return [None] * n
    tr_list, pdm_list, ndm_list = [0.0], [0.0], [0.0]
    for i in range(1, n):
        h, l = candles[i]["high"], candles[i]["low"]
        ph, pl, pc = candles[i - 1]["high"], candles[i - 1]["low"], candles[i - 1]["close"]
        tr_list.append(max(h - l, abs(h - pc), abs(l - pc)))
        up_m, dn_m = h - ph, pl - l
        pdm_list.append(up_m if (up_m > dn_m and up_m > 0) else 0.0)
        ndm_list.append(dn_m if (dn_m > up_m and dn_m > 0) else 0.0)

    atr_s = sum(tr_list[1:period + 1])
    pdm_s = sum(pdm_list[1:period + 1])
    ndm_s = sum(ndm_list[1:period + 1])
    dx_vals: List[float] = []
    out: List[Optional[float]] = [None] * n
    for i in range(period, n):
        if i > period:
            atr_s = atr_s - (atr_s / period) + tr_list[i]
            pdm_s = pdm_s - (pdm_s / period) + pdm_list[i]
            ndm_s = ndm_s - (ndm_s / period) + ndm_list[i]
        pdi = (100.0 * pdm_s / atr_s) if atr_s > 0 else 0.0
        ndi = (100.0 * ndm_s / atr_s) if atr_s > 0 else 0.0
        dx = (100.0 * abs(pdi - ndi) / (pdi + ndi)) if (pdi + ndi) > 0 else 0.0
        dx_vals.append(dx)
        if len(dx_vals) == period:
            out[i] = round(sum(dx_vals) / period, 2)
        elif len(dx_vals) > period and out[i - 1] is not None:
            out[i] = round((out[i - 1] * (period - 1) + dx) / period, 2)
    return out


def run_validator_backtest(
    candles: List[Dict[str, Any]],
    st_data: Dict[str, Any],
    ema21_arr: List[Optional[float]],
    rsi_arr: List[Optional[float]],
    is_intraday: bool = True,
) -> Dict[str, Any]:
    """
    7-Point Institutional Pullback-Confirmation Live Backtest (Zero Look-Ahead):
    1) Pullback-Confirmation Entry (dipped into EMA21/50 value zone + Nison reversal candle)
    2) Structural Swing-Protected SL (beyond 14-bar swing extreme + 0.75 ATR, 2.3x-3.1x ATR)
    3) Scaled High-WR TP1 (0.52R BE Lock) -> TP2 (1.25R) -> TP3 (2.15R) -> TP4 (3.15R runner)
    4) Hard ADX(14) Chop Filter (blocks flat dead ranges)
    5) Point-in-Time HTF Trend Alignment (EMA21/EMA50/EMA200 + EMA50 slope)
    6) Dealing Range Zone + Footprint Delta Gate
    7) Ultra-Selective Cooldown (>= 8 bars)
    """
    n = len(candles)
    atrs = st_data.get("raw_atrs") or []
    if n < 60 or len(atrs) != n:
        return {
            "score": 68,
            "verdict": "MODERATE — WAIT FOR CONFIRMATION",
            "trades_tested": 0,
            "tp1_hit_rate_pct": 0.0,
            "full_rr_win_rate_pct": 0.0,
            "profit_factor": 1.0,
            "net_r": 0.0,
            "strategy_name": "AUREUS 7-Point Pullback + Swing-SL + ADX Engine",
        }

    closes = [c["close"] for c in candles]
    e50_arr = ema_series(closes, 50)
    e200_arr = ema_series(closes, 200)
    adx_arr = adx_series(candles, 14)

    trades_r: List[float] = []
    tp1_hits = 0
    rr3_hits = 0
    sl_mult_base = 2.30 if is_intraday else 2.50
    closed_end = n - 1
    i = 55
    while i < closed_end - 2:
        atr_i = atrs[i]
        adx_i = adx_arr[i]
        e21 = ema21_arr[i]
        e50 = e50_arr[i]
        r_i = rsi_arr[i]
        r_p = rsi_arr[i - 1]
        if not atr_i or adx_i is None or e21 is None or e50 is None or r_i is None or r_p is None:
            i += 1
            continue

        # Point #4: Hard Market-Regime / ADX Chop Filter
        ema_sep = abs(e21 - e50) / max(atr_i, 1e-9)
        if adx_i < 19.0 and ema_sep < 0.42:
            i += 1
            continue

        c, p1, p2 = candles[i], candles[i - 1], candles[i - 2]
        rng = max(c["high"] - c["low"], 1e-9)
        body = abs(c["close"] - c["open"])
        c_lower = min(c["open"], c["close"]) - c["low"]
        c_upper = c["high"] - max(c["open"], c["close"])
        close_pos = (c["close"] - c["low"]) / rng
        delta_pct = ((0.15 + 0.70 * close_pos) * 2.0 - 1.0) * 100.0

        rw = candles[max(0, i - 39):i + 1]
        r_hi, r_lo = max(b["high"] for b in rw), min(b["low"] for b in rw)
        loc_pct = ((c["close"] - r_lo) / max(r_hi - r_lo, 1e-9)) * 100.0

        # Point #5: Strict Point-in-Time HTF Trend Alignment
        e50_up = e50 > e50_arr[i - 5] if e50_arr[i - 5] is not None else True
        e50_dn = e50 < e50_arr[i - 5] if e50_arr[i - 5] is not None else True
        e200 = e200_arr[i]
        htf_bull = (e21 > e50) and e50_up and (e200 is None or e50 >= e200 * 0.998)
        htf_bear = (e21 < e50) and e50_dn and (e200 is None or e50 <= e200 * 1.002)

        # Point #1 & #6: Pullback into EMA21/50 Value Zone + Nison Confirmation + Footprint Delta
        dipped_bull = min(c["low"], p1["low"], p2["low"]) <= e21 + atr_i * 0.30 and c["close"] >= e50 - atr_i * 0.45
        bounced_bear = max(c["high"], p1["high"], p2["high"]) >= e21 - atr_i * 0.30 and c["close"] <= e50 + atr_i * 0.45
        bull_candle = (c["close"] > c["open"] and delta_pct >= 12.0 and c["close"] > p1["open"]) or (c_lower >= body * 1.6 and close_pos >= 0.60)
        bear_candle = (c["close"] < c["open"] and delta_pct <= -12.0 and c["close"] < p1["open"]) or (c_upper >= body * 1.6 and close_pos <= 0.40)

        contra_bull = (loc_pct <= 18.0 and r_i <= 34.0 and r_i > r_p and bull_candle)
        contra_bear = (loc_pct >= 82.0 and r_i >= 66.0 and r_i < r_p and bear_candle)

        side = None
        if (htf_bull and dipped_bull and bull_candle and 40 <= r_i <= 64 and r_i >= r_p and loc_pct <= 72.0) or contra_bull:
            side = "BUY"
        elif (htf_bear and bounced_bear and bear_candle and 36 <= r_i <= 60 and r_i <= r_p and loc_pct >= 28.0) or contra_bear:
            side = "SELL"

        if not side:
            i += 1
            continue

        entry = c["close"]
        # Point #2: Structural Swing-Protected SL
        if side == "BUY":
            sw_lo = min(b["low"] for b in candles[max(0, i - 14):i + 1])
            risk = max(atr_i * sl_mult_base, min(atr_i * 3.1, (entry - sw_lo) + atr_i * 0.75))
            sl = entry - risk
            tp1, tp2, tp3, tp4 = entry + risk * 0.52, entry + risk * 1.25, entry + risk * 2.15, entry + risk * 3.15
        else:
            sw_hi = max(b["high"] for b in candles[max(0, i - 14):i + 1])
            risk = max(atr_i * sl_mult_base, min(atr_i * 3.1, (sw_hi - entry) + atr_i * 0.75))
            sl = entry + risk
            tp1, tp2, tp3, tp4 = entry - risk * 0.52, entry - risk * 1.25, entry - risk * 2.15, entry - risk * 3.15

        sl_eps = max(atr_i * 0.12, risk * 0.04)
        h1 = h2 = h3 = h4 = hsl = False
        exit_j = closed_end
        for j in range(i + 1, n):
            cj = candles[j]
            same = (j == i + 1)
            if side == "BUY":
                if not h1 and ((cj["close"] < sl - sl_eps * 0.5) if same else ((cj["close"] < sl) or (cj["low"] < sl - sl_eps))):
                    hsl = True; exit_j = j; break
                if not h1 and cj["high"] >= tp1: h1 = True
                if not h2 and cj["high"] >= tp2: h2 = True
                if not h3 and cj["high"] >= tp3: h3 = True
                if not h4 and cj["high"] >= tp4: h4 = True; exit_j = j; break
                if h1 and not same and cj["low"] <= entry: exit_j = j; break
            else:
                if not h1 and ((cj["close"] > sl + sl_eps * 0.5) if same else ((cj["close"] > sl) or (cj["high"] > sl + sl_eps))):
                    hsl = True; exit_j = j; break
                if not h1 and cj["low"] <= tp1: h1 = True
                if not h2 and cj["low"] <= tp2: h2 = True
                if not h3 and cj["low"] <= tp3: h3 = True
                if not h4 and cj["low"] <= tp4: h4 = True; exit_j = j; break
                if h1 and not same and cj["high"] >= entry: exit_j = j; break

        if h1:
            tp1_hits += 1
            if h3 or h4:
                rr3_hits += 1
            # Scaled profit booking: 50% @ TP1 (0.52R) + 25% @ TP2 (1.25R) + 15% @ TP3 (2.15R) + 10% @ TP4 (3.15R)
            outcome_r = 0.52 * 0.50 + (1.25 * 0.25 if h2 else 0.0) + (2.15 * 0.15 if h3 else 0.0) + (3.15 * 0.10 if h4 else 0.0)
            trades_r.append(round(outcome_r, 2))
        elif hsl:
            trades_r.append(-1.0)
        i = max(i + 8, exit_j + 2)

    total = len(trades_r)
    if total == 0:
        return {
            "score": 72,
            "verdict": "SELECTIVE — WAITING FOR A+ PULLBACK",
            "trades_tested": 0,
            "tp1_hit_rate_pct": 0.0,
            "full_rr_win_rate_pct": 0.0,
            "profit_factor": 1.0,
            "net_r": 0.0,
            "strategy_name": "AUREUS 7-Point Pullback + Swing-SL + ADX Engine",
        }

    gross_win = sum(r for r in trades_r if r > 0)
    gross_loss = abs(sum(r for r in trades_r if r < 0))
    pf = round(gross_win / gross_loss, 2) if gross_loss > 0 else round(gross_win + 2.0, 2)
    tp1_rate = round((tp1_hits / total) * 100.0, 1)
    rr3_rate = round((rr3_hits / total) * 100.0, 1)
    net_r = round(sum(trades_r), 2)

    score = int(max(35, min(98, round(38 + (tp1_rate * 0.48) + min(20, pf * 6.5)))))
    if score >= 80:
        verdict = "ELITE 7-PT VALIDATION — HIGH-PROBABILITY PULLBACKS"
    elif score >= 68:
        verdict = "STRONG VALIDATION — ENTER ON PULLBACK CONFIRMATION"
    else:
        verdict = "CHOPPY REGIME — SELECTIVE PULLBACKS ONLY"

    return {
        "score": score,
        "verdict": verdict,
        "trades_tested": total,
        "tp1_hit_rate_pct": tp1_rate,
        "full_rr_win_rate_pct": rr3_rate,
        "profit_factor": pf,
        "net_r": net_r,
        "strategy_name": "AUREUS 7-Point Pullback + Swing-SL + ADX Engine",
    }


def analyze_trendline_context(
    candles: List[Dict[str, Any]],
    atr_val: Optional[float] = None,
    is_intraday: bool = True,
) -> Dict[str, Any]:
    """
    Pure Outer-Envelope Trendline Analysis (Support & Resistance trendline slopes + price position).
    ZERO VWAP / ZERO CHoCH-BOS dependency.
    """
    recent = candles[-100:] if len(candles) > 100 else candles
    if len(recent) < 18:
        return {
            "direction": "NEUTRAL",
            "slope_dir": "SIDEWAYS",
            "score": 0.0,
            "upper_level": None,
            "lower_level": None,
            "detail": "Building outer trendlines",
        }

    atr_v = atr_val or _calc_local_atr(recent, 14)
    highs, lows = _extract_pivots(recent, window=3 if is_intraday else 4)
    up_tl = _best_outer_trendline(recent, highs, is_upper=True, atr_val=atr_v)
    lo_tl = _best_outer_trendline(recent, lows, is_upper=False, atr_val=atr_v)

    n = len(recent)
    cur = recent[-1]["close"]
    score = 0.0
    upper_lvl = None
    lower_lvl = None
    notes = []

    if up_tl:
        s_u = up_tl["slope"]
        upper_lvl = up_tl["p2"]["price"] + s_u * ((n - 1) - up_tl["p2"]["idx"])
        if s_u > 0:
            score += 18.0
            notes.append("Rising Resistance TL")
        elif s_u < 0:
            score -= 18.0
            notes.append("Falling Resistance TL")
        if cur > upper_lvl + atr_v * 0.15:
            score += 24.0
            notes.append("Bullish TL Breakout")
        elif abs(cur - upper_lvl) <= atr_v * 0.65 and cur <= upper_lvl:
            score -= 10.0

    if lo_tl:
        s_l = lo_tl["slope"]
        lower_lvl = lo_tl["p2"]["price"] + s_l * ((n - 1) - lo_tl["p2"]["idx"])
        if s_l > 0:
            score += 22.0
            notes.append("Rising Support TL")
        elif s_l < 0:
            score -= 22.0
            notes.append("Falling Support TL")
        if cur < lower_lvl - atr_v * 0.15:
            score -= 24.0
            notes.append("Bearish TL Breakdown")
        elif abs(cur - lower_lvl) <= atr_v * 0.65 and cur >= lower_lvl:
            score += 10.0

    if score >= 14:
        direction = "BULLISH"
        slope_dir = "UPWARD"
    elif score <= -14:
        direction = "BEARISH"
        slope_dir = "DOWNWARD"
    else:
        direction = "NEUTRAL"
        slope_dir = "SIDEWAYS"

    return {
        "direction": direction,
        "slope_dir": slope_dir,
        "score": max(-60.0, min(60.0, round(score, 1))),
        "upper_level": _r(upper_lvl, cur) if upper_lvl is not None else None,
        "lower_level": _r(lower_lvl, cur) if lower_lvl is not None else None,
        "detail": " · ".join(notes[:2]) if notes else f"Outer Trendlines {slope_dir}",
    }


def compute_mtf_trends(
    mtf_candles: Dict[str, List[Dict[str, Any]]],
    price_ref: float,
) -> Dict[str, Any]:
    """
    Computes clear BULLISH / BEARISH Trendline + RSI + EMA trends for:
    Daily (1D), 4 Hours (4H), 1 Hour (1H), 30 Minutes (30m), 15 Minutes (15m), 5 Minutes (5m).
    """
    tf_meta = [
        ("1d", "Daily (1D)"),
        ("4h", "4 Hours (4H)"),
        ("1h", "1 Hour (1H)"),
        ("30m", "30 Minutes (30m)"),
        ("15m", "15 Minutes (15m)"),
        ("5m", "5 Minutes (5m)"),
    ]
    items: List[Dict[str, Any]] = []
    bull_count = 0
    bear_count = 0

    for tf_key, label in tf_meta:
        cands = mtf_candles.get(tf_key) or []
        if len(cands) < 15:
            items.append({
                "tf": tf_key,
                "label": label,
                "trend": "NEUTRAL",
                "strength": "WAITING",
                "trendline_dir": "SIDEWAYS",
                "trendline_detail": "Loading candles",
                "rsi14": None,
                "rsi_state": "--",
                "ema_note": "--",
                "price": None,
            })
            continue

        closes = [c["close"] for c in cands]
        cur = closes[-1]
        is_intra_tf = tf_key in ("5m", "15m", "30m", "1h")
        atr_v = atr_calc(cands, 14) or (cur * 0.002)
        tl = analyze_trendline_context(cands, atr_v, is_intraday=is_intra_tf)
        rsi_arr = rsi_series(closes, 14)
        r_now = rsi_arr[-1] if rsi_arr else None
        r_prev = rsi_arr[-2] if len(rsi_arr) >= 2 else r_now
        e20 = ema_series(closes, 20)[-1] if len(closes) >= 20 else cur
        e50 = ema_series(closes, 50)[-1] if len(closes) >= 50 else e20

        # Score purely from Trendline (45%) + RSI (35%) + EMA20/50 (20%)
        t_score = 0.0
        t_score += tl["score"] * 0.75  # up to +-45
        if r_now is not None:
            if r_now >= 55:
                t_score += 25.0
            elif r_now >= 50:
                t_score += 10.0
            elif r_now <= 45:
                t_score -= 25.0
            else:
                t_score -= 10.0
            if r_prev is not None:
                t_score += 10.0 if r_now > r_prev else (-10.0 if r_now < r_prev else 0.0)
        if e20 and e50:
            if cur > e20 and e20 > e50:
                t_score += 20.0
                ema_note = "Above EMA20 > EMA50"
            elif cur < e20 and e20 < e50:
                t_score -= 20.0
                ema_note = "Below EMA20 < EMA50"
            elif cur > e20:
                t_score += 8.0
                ema_note = "Above EMA20"
            else:
                t_score -= 8.0
                ema_note = "Below EMA20"
        else:
            ema_note = "--"

        trend = "BULLISH" if t_score >= 0 else "BEARISH"
        if trend == "BULLISH":
            bull_count += 1
        else:
            bear_count += 1

        strength = "STRONG" if abs(t_score) >= 42 else ("MODERATE" if abs(t_score) >= 18 else "EARLY")
        if r_now is None:
            rsi_state = "--"
        elif r_now >= 70:
            rsi_state = "OVERBOUGHT"
        elif r_now <= 30:
            rsi_state = "OVERSOLD"
        elif r_now >= 54:
            rsi_state = "BULLISH"
        elif r_now <= 46:
            rsi_state = "BEARISH"
        else:
            rsi_state = "MID-LINE"

        items.append({
            "tf": tf_key,
            "label": label,
            "trend": trend,
            "strength": strength,
            "score": round(t_score, 1),
            "trendline_dir": tl["slope_dir"],
            "trendline_detail": tl["detail"],
            "rsi14": r_now,
            "rsi_state": rsi_state,
            "ema_note": ema_note,
            "price": _r(cur, price_ref),
        })

    total = bull_count + bear_count
    overall = "BULLISH" if bull_count > bear_count else ("BEARISH" if bear_count > bull_count else "MIXED")
    return {
        "overall": overall,
        "bullish_count": bull_count,
        "bearish_count": bear_count,
        "total": total,
        "summary": f"{bull_count}/{total} Bullish · {bear_count}/{total} Bearish (Trendline + RSI)",
        "items": items,
    }


TF_SECONDS_MAP = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


def scan_timeframe_signals(
    symbol: str,
    timeframe: str,
    candles: List[Dict[str, Any]],
    current_price: float,
    htf_bias: str = "NEUTRAL",
    htf_rsi: Optional[float] = None,
    pattern_dir: str = "NEUTRAL",
    order_flow: Optional[Dict[str, Any]] = None,
    footprint: Optional[Dict[str, Any]] = None,
    bulkowski: Optional[Dict[str, Any]] = None,
    vela: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], int, Dict[str, Any]]:
    """
    Deterministic Closed-Candle Signal Scanner powered by:
    TRENDLINE + RSI + ORDER BOOK / LIQUIDITY + FOOTPRINT CHART + ADAPTIVE SL-FAILURE LEARNING!
    - NO DAILY SIGNAL LIMIT (unlimited signals in both Primary & Alternate!)
    - Signal Time = Exact Issued Time (candle close timestamp = c['time'] + tf_sec)
    - Full Lifecycle History: Given Time -> Entry Hit Time -> TP1..TP4 Hit Times OR FAILED (SL Hit) Time + Exact Failure Reason!
    - Adaptive Learning: Studies prior SL failures on this timeframe and adapts SL buffer, HTF filter,
      RSI entry band, and Footprint Delta trap protection on active/new signals!
    """
    n = len(candles)
    if n < 30:
        return [], 0, compute_sl_adaptation_profile([], timeframe in ("1m", "5m", "15m", "30m", "1h"))

    tf_sec = TF_SECONDS_MAP.get(timeframe, 900)
    is_intraday = timeframe in ("1m", "5m", "15m", "30m", "1h")
    closes = [c["close"] for c in candles]
    e21_arr = ema_series(closes, 21)
    e50_arr = ema_series(closes, 50)
    e200_arr = ema_series(closes, 200)
    rsi_arr = rsi_series(closes, 14)
    adx_arr = adx_series(candles, 14)
    st_data = supertrend_calc(candles, period=10, multiplier=2.2 if is_intraday else 2.8)
    atrs = st_data.get("raw_atrs") or []
    if len(atrs) != n:
        return [], 0, compute_sl_adaptation_profile([], is_intraday)

    # Order book & Footprint context (applied to recent/live bars)
    of = order_flow or {}
    of_avail = bool(of.get("available"))
    of_bias = of.get("liquidity_bias", "NEUTRAL")
    of_score = float(of.get("order_flow_score", 0.0))
    ask_walls = of.get("ask_walls") or []
    bid_walls = of.get("bid_walls") or []

    fp = footprint or {}
    fp_avail = bool(fp.get("available"))
    fp_bias = fp.get("footprint_bias", "NEUTRAL")
    fp_abs = fp.get("absorption", "NONE")
    fp_stack = fp.get("stacked_imbalance", "NONE")
    fp_div = fp.get("delta_divergence", "NONE")

    bk = bulkowski or {}
    bk_matched = bool(bk.get("matched"))
    bk_delta = int(bk.get("score_delta", 0))
    bk_grade = bk.get("reliability_grade", "NEUTRAL")
    bk_busted = bk.get("busted_alert")

    vl = vela or {}
    vl_avail = bool(vl.get("available"))
    vl_bias = vl.get("vela_bias", "NEUTRAL")
    vl_trail_bias = vl.get("smart_trail_bias", "NEUTRAL")
    vl_mf = float(vl.get("money_flow", 50.0))
    vl_overflow = vl.get("overflow_warning")

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    today_ymd = (now_utc.year, now_utc.month, now_utc.day)
    closed_end = n - 1  # Strictly closed bars so signals NEVER repaint!

    signals_found: List[Dict[str, Any]] = []
    prior_failures_seen: List[Dict[str, Any]] = []
    today_count = 0
    cooldown_until = 20
    # Scan FULL available history (not just last 80 bars / 2 days!) across days/weeks/months
    max_bars_scan = 260 if timeframe in ("1m", "5m") else 480
    scan_start = max(20, closed_end - max_bars_scan)
    i = scan_start

    while i < closed_end:
        if i < cooldown_until:
            i += 1
            continue

        atr_i = atrs[i]
        e21 = e21_arr[i]
        e50 = e50_arr[i]
        e200 = e200_arr[i]
        adx_i = adx_arr[i]
        r_i = rsi_arr[i]
        r_prev = rsi_arr[i - 1] if i > 0 else None
        r_prev2 = rsi_arr[i - 2] if i > 1 else None
        if not atr_i or not e21 or not e50 or r_i is None or r_prev is None:
            i += 1
            continue

        # 7-POINT UPGRADE #4: Hard Market-Regime / ADX Chop Filter (skip dead sideways ranges!)
        ema_sep = abs(e21 - e50) / max(atr_i, 1e-9)
        if (adx_i is not None and adx_i < 19.0) and ema_sep < 0.42:
            i += 1
            continue

        # 7-POINT UPGRADE #5: Strict Point-in-Time HTF Trend (zero static today-bias leakage!)
        e50_prev5 = e50_arr[max(0, i - 5)]
        e50_up = (e50_prev5 is None) or (e50 > e50_prev5)
        e50_dn = (e50_prev5 is None) or (e50 < e50_prev5)
        pit_htf_bull = (e21 > e50) and e50_up and (e200 is None or e50 >= e200 * 0.998)
        pit_htf_bear = (e21 < e50) and e50_dn and (e200 is None or e50 <= e200 * 1.002)
        bar_htf_bias = "BULLISH" if pit_htf_bull else ("BEARISH" if pit_htf_bear else "NEUTRAL")

        c = candles[i]
        p1 = candles[i - 1]
        p2_bar = candles[i - 2] if i >= 2 else p1
        c_rng = max(c["high"] - c["low"], 1e-9)
        c_body = abs(c["close"] - c["open"])
        body_ratio = c_body / c_rng
        is_bull = c["close"] > c["open"]
        is_bear = c["close"] < c["open"]
        # 7-POINT UPGRADE #1: Pullback-into-Value-Zone Detection (stops chasing extended candles!)
        dipped_bull_pb = min(c["low"], p1["low"], p2_bar["low"]) <= e21 + atr_i * 0.35 and c["close"] >= e50 - atr_i * 0.50
        bounced_bear_pb = max(c["high"], p1["high"], p2_bar["high"]) >= e21 - atr_i * 0.35 and c["close"] <= e50 + atr_i * 0.50

        # Local rolling Outer Trendlines using closed bars up to i (no look-ahead!)
        win_slice = candles[max(0, i - 36):i + 1]
        p_hi, p_lo = _extract_pivots(win_slice, window=2)
        up_tl = _best_outer_trendline(win_slice, p_hi, is_upper=True, atr_val=atr_i)
        lo_tl = _best_outer_trendline(win_slice, p_lo, is_upper=False, atr_val=atr_i)
        w_last = len(win_slice) - 1

        up_tl_y = (up_tl["p2"]["price"] + up_tl["slope"] * (w_last - up_tl["p2"]["idx"])) if up_tl else None
        lo_tl_y = (lo_tl["p2"]["price"] + lo_tl["slope"] * (w_last - lo_tl["p2"]["idx"])) if lo_tl else None
        up_slope = up_tl["slope"] if up_tl else 0.0
        lo_slope = lo_tl["slope"] if lo_tl else 0.0

        prev12 = candles[max(0, i - 14):i - 1]
        prev_hi = max(b["high"] for b in prev12) if prev12 else c["high"]
        prev_lo = min(b["low"] for b in prev12) if prev12 else c["low"]

        vol_win = [candles[k].get("volume", 0.0) for k in range(max(0, i - 20), i)]
        avg_vol = (sum(vol_win) / len(vol_win)) if vol_win else 0.0
        vol_ok = (avg_vol <= 0) or (c.get("volume", 0.0) >= avg_vol * 1.05)

        best_side = None
        best_score = 0
        best_reason = ""
        best_vela_mode = "CONFIRMATION"
        best_nison_tag = None

        # Precompute local rolling Dealing Range (LuxAlgo Vela Premium/Discount, no look-ahead)
        rng_win = candles[max(0, i - 39):i + 1]
        r_win_hi = max(b["high"] for b in rng_win)
        r_win_lo = min(b["low"] for b in rng_win)
        local_range_pct = ((c["close"] - r_win_lo) / max(r_win_hi - r_win_lo, 1e-6)) * 100.0
        p2 = candles[i - 2] if i >= 2 else p1
        p1_mid = (p1["open"] + p1["close"]) / 2.0
        p1_body = abs(p1["close"] - p1["open"])
        c_upper = max(0.0, c["high"] - max(c["open"], c["close"]))
        c_lower = max(0.0, min(c["open"], c["close"]) - c["low"])

        for cand_side in ("BUY", "SELL"):
            sc = 0
            reasons_hit: List[str] = []
            nison_hit: Optional[str] = None

            if cand_side == "BUY":
                # 1. TRENDLINE Direction + Touch / Breakout Retest (28 pts)
                tl_rising = (lo_slope > 0) or (up_slope > 0)
                tl_support_bounce = (lo_tl_y is not None) and (c["low"] <= lo_tl_y + atr_i * 0.75) and (c["close"] >= lo_tl_y - atr_i * 0.15)
                tl_break_up = (up_tl_y is not None) and (up_slope < 0) and (c["close"] > up_tl_y) and (p1["close"] <= up_tl_y + atr_i * 0.35)
                if tl_break_up:
                    sc += 28
                    reasons_hit.append("Resistance Trendline Breakout")
                elif tl_rising and tl_support_bounce:
                    sc += 28
                    reasons_hit.append("Rising Support Trendline Bounce")
                elif tl_support_bounce or tl_rising:
                    sc += 20
                    reasons_hit.append("Support Trendline Aligned")
                elif c["low"] <= e21 * 1.0012 and c["close"] > e21:
                    sc += 14
                    reasons_hit.append("EMA21 Dynamic Trendline Bounce")

                # 2. RSI (14) Momentum + RSI Slope + Higher-TF RSI (26 pts)
                rsi_rising = r_i > r_prev and (r_prev2 is None or r_i >= r_prev2)
                if 45 <= r_i <= 66 and rsi_rising:
                    sc += 18
                    reasons_hit.append(f"RSI({r_i:.0f}) Rising Bullish")
                elif r_i < 45 and rsi_rising and r_i >= 30:
                    sc += 16
                    reasons_hit.append(f"RSI({r_i:.0f}) Oversold Reversal")
                elif 44 <= r_i <= 68:
                    sc += 10
                if htf_rsi is None or htf_rsi >= 48:
                    sc += 8
                elif htf_rsi >= 42:
                    sc += 4

                # 3. Steve Nison (2nd Ed.) Candlestick Confirmation (18 pts + Vol bonus)
                engulf_bull = (p1["close"] < p1["open"]) and is_bull and c["close"] >= p1["open"] and c["open"] <= p1["close"]
                piercing_bull = (p1["close"] < p1["open"]) and (p1_body >= atr_i * 0.55) and is_bull and c["open"] <= p1["close"] * 1.0015 and c["close"] > p1_mid
                hammer_bull = is_bull and c_lower >= c_body * 2.0 and c_upper <= max(c_body * 0.45, c_rng * 0.14)
                belthold_bull = is_bull and body_ratio >= 0.72 and c_lower <= c_rng * 0.08 and c_body >= atr_i * 0.55
                mstar_bull = (p2["close"] < p2["open"]) and abs(p1["close"] - p1["open"]) <= max(p1["high"] - p1["low"], 1e-6) * 0.32 and is_bull and c["close"] > (p2["open"] + p2["close"]) / 2.0
                spring_bull = (c["low"] < prev_lo) and (c["close"] > prev_lo)
                if spring_bull:
                    sc += 18
                    nison_hit = "Nison Spring (Fakeout Sweep)"
                    reasons_hit.append(nison_hit)
                elif engulf_bull or mstar_bull:
                    sc += 18
                    nison_hit = "Nison Morning Star" if mstar_bull else "Nison Bullish Engulfing"
                    reasons_hit.append(nison_hit)
                elif hammer_bull or piercing_bull or belthold_bull:
                    sc += 16
                    nison_hit = "Nison Hammer" if hammer_bull else ("Nison Piercing (>50%)" if piercing_bull else "Nison Bullish Belt-Hold")
                    reasons_hit.append(nison_hit)
                elif is_bull and body_ratio >= 0.45:
                    sc += 10
                if nison_hit and vol_ok:
                    sc = min(100, sc + 3)

                # 4. EMA21/50 + Higher-TF Trend (12 pts)
                if c["close"] > e21 and (e50 is None or c["close"] >= e50 * 0.999):
                    sc += 7
                elif c["close"] > e21:
                    sc += 4
                if htf_bias == "BULLISH":
                    sc += 5
                elif htf_bias == "NEUTRAL":
                    sc += 3

                # 5. Structure / Pattern & Volume (8 pts)
                higher_low = min(b["low"] for b in candles[max(0, i - 4):i + 1]) >= prev_lo - atr_i * 0.3
                if higher_low:
                    sc += 4
                if pattern_dir == "BULLISH" or vol_ok:
                    sc += 4

                # 6. Structural Room for >3.5R TPs (8 pts)
                if (prev_hi - c["close"]) >= atr_i * 1.4 or c["close"] > prev_hi:
                    sc += 8
            else:
                # 1. TRENDLINE Direction + Touch / Breakdown Retest (28 pts)
                tl_falling = (up_slope < 0) or (lo_slope < 0)
                tl_res_reject = (up_tl_y is not None) and (c["high"] >= up_tl_y - atr_i * 0.75) and (c["close"] <= up_tl_y + atr_i * 0.15)
                tl_break_dn = (lo_tl_y is not None) and (lo_slope > 0) and (c["close"] < lo_tl_y) and (p1["close"] >= lo_tl_y - atr_i * 0.35)
                if tl_break_dn:
                    sc += 28
                    reasons_hit.append("Support Trendline Breakdown")
                elif tl_falling and tl_res_reject:
                    sc += 28
                    reasons_hit.append("Falling Resistance Trendline Rejection")
                elif tl_res_reject or tl_falling:
                    sc += 20
                    reasons_hit.append("Resistance Trendline Aligned")
                elif c["high"] >= e21 * 0.9988 and c["close"] < e21:
                    sc += 14
                    reasons_hit.append("EMA21 Dynamic Trendline Rejection")

                # 2. RSI (14) Momentum + RSI Slope + Higher-TF RSI (26 pts)
                rsi_falling = r_i < r_prev and (r_prev2 is None or r_i <= r_prev2)
                if 34 <= r_i <= 55 and rsi_falling:
                    sc += 18
                    reasons_hit.append(f"RSI({r_i:.0f}) Falling Bearish")
                elif r_i > 55 and rsi_falling and r_i <= 70:
                    sc += 16
                    reasons_hit.append(f"RSI({r_i:.0f}) Overbought Rejection")
                elif 32 <= r_i <= 56:
                    sc += 10
                if htf_rsi is None or htf_rsi <= 52:
                    sc += 8
                elif htf_rsi <= 58:
                    sc += 4

                # 3. Steve Nison (2nd Ed.) Candlestick Confirmation (18 pts + Vol bonus)
                engulf_bear = (p1["close"] > p1["open"]) and is_bear and c["close"] <= p1["open"] and c["open"] >= p1["close"]
                darkcloud_bear = (p1["close"] > p1["open"]) and (p1_body >= atr_i * 0.55) and is_bear and c["open"] >= p1["close"] * 0.9985 and c["close"] < p1_mid
                star_bear = is_bear and c_upper >= c_body * 2.0 and c_lower <= max(c_body * 0.45, c_rng * 0.14)
                belthold_bear = is_bear and body_ratio >= 0.72 and c_upper <= c_rng * 0.08 and c_body >= atr_i * 0.55
                estar_bear = (p2["close"] > p2["open"]) and abs(p1["close"] - p1["open"]) <= max(p1["high"] - p1["low"], 1e-6) * 0.32 and is_bear and c["close"] < (p2["open"] + p2["close"]) / 2.0
                upthrust_bear = (c["high"] > prev_hi) and (c["close"] < prev_hi)
                if upthrust_bear:
                    sc += 18
                    nison_hit = "Nison Upthrust (Fakeout Sweep)"
                    reasons_hit.append(nison_hit)
                elif engulf_bear or estar_bear:
                    sc += 18
                    nison_hit = "Nison Evening Star" if estar_bear else "Nison Bearish Engulfing"
                    reasons_hit.append(nison_hit)
                elif star_bear or darkcloud_bear or belthold_bear:
                    sc += 16
                    nison_hit = "Nison Shooting Star" if star_bear else ("Nison Dark-Cloud (>50%)" if darkcloud_bear else "Nison Bearish Belt-Hold")
                    reasons_hit.append(nison_hit)
                elif is_bear and body_ratio >= 0.45:
                    sc += 10
                if nison_hit and vol_ok:
                    sc = min(100, sc + 3)

                # 4. EMA21/50 + Higher-TF Trend (12 pts)
                if c["close"] < e21 and (e50 is None or c["close"] <= e50 * 1.001):
                    sc += 7
                elif c["close"] < e21:
                    sc += 4
                if htf_bias == "BEARISH":
                    sc += 5
                elif htf_bias == "NEUTRAL":
                    sc += 3

                # 5. Structure / Pattern & Volume (8 pts)
                lower_high = max(b["high"] for b in candles[max(0, i - 4):i + 1]) <= prev_hi + atr_i * 0.3
                if lower_high:
                    sc += 4
                if pattern_dir == "BEARISH" or vol_ok:
                    sc += 4

                # 6. Structural Room for >3.5R TPs (8 pts)
                if (c["close"] - prev_lo) >= atr_i * 1.4 or c["close"] < prev_lo:
                    sc += 8

            # 7. Order Book + Liquidity & Footprint Chart Integration (Bid/Ask Absorption, Delta, Imbalance)
            # Compute local closed-candle footprint delta proxy (no look-ahead!)
            c_close_pos = (c["close"] - c["low"]) / c_rng
            bar_delta_pct = round(((0.15 + 0.70 * c_close_pos) * 2.0 - 1.0) * 100.0, 1)
            bar_buy_abs = vol_ok and (min(c["open"], c["close"]) - c["low"]) >= c_rng * 0.42 and c_close_pos >= 0.52
            bar_sell_abs = vol_ok and (c["high"] - max(c["open"], c["close"])) >= c_rng * 0.42 and c_close_pos <= 0.48

            want_dir = "BULLISH" if cand_side == "BUY" else "BEARISH"
            if cand_side == "BUY":
                if bar_buy_abs or bar_delta_pct >= 36.0:
                    sc = min(100, sc + 6)
                    reasons_hit.append("Footprint Buy Absorption" if bar_buy_abs else f"Footprint Delta +{bar_delta_pct:.0f}%")
                elif bar_sell_abs or bar_delta_pct <= -36.0:
                    sc = max(0, sc - 6)
            else:
                if bar_sell_abs or bar_delta_pct <= -36.0:
                    sc = min(100, sc + 6)
                    reasons_hit.append("Footprint Sell Absorption" if bar_sell_abs else f"Footprint Delta {bar_delta_pct:.0f}%")
                elif bar_buy_abs or bar_delta_pct >= 36.0:
                    sc = max(0, sc - 6)

            if of_avail and (closed_end - i) <= 10:
                if of_bias == want_dir:
                    boost = 7 if abs(of_score) >= 25 else 4
                    sc = min(100, sc + boost)
                    reasons_hit.append(f"Order Book {want_dir} ({of_score:+.0f})")
                elif of_bias != "NEUTRAL" and of_bias != want_dir:
                    sc = max(0, sc - 5)
                if cand_side == "BUY" and ask_walls:
                    near_ask = ask_walls[0]["price"]
                    if c["close"] < near_ask and (near_ask - c["close"]) <= atr_i * 0.45:
                        sc = max(0, sc - 4)
                elif cand_side == "SELL" and bid_walls:
                    near_bid = bid_walls[0]["price"]
                    if c["close"] > near_bid and (c["close"] - near_bid) <= atr_i * 0.45:
                        sc = max(0, sc - 4)

            if fp_avail and (closed_end - i) <= 10:
                if fp_bias == want_dir:
                    sc = min(100, sc + 5)
                if (cand_side == "BUY" and (fp_abs == "BUY_ABSORPTION" or fp_stack == "BUY_IMBALANCE" or fp_div == "BULLISH_DIVERGENCE")) or (
                    cand_side == "SELL" and (fp_abs == "SELL_ABSORPTION" or fp_stack == "SELL_IMBALANCE" or fp_div == "BEARISH_DIVERGENCE")
                ):
                    sc = min(100, sc + 4)
                elif (cand_side == "BUY" and (fp_abs == "SELL_ABSORPTION" or fp_div == "BEARISH_DIVERGENCE")) or (
                    cand_side == "SELL" and (fp_abs == "BUY_ABSORPTION" or fp_div == "BULLISH_DIVERGENCE")
                ):
                    sc = max(0, sc - 7)

            # 8. REAL ADAPTIVE SL-FAILURE LEARNING: Apply rules learned from prior SL hits on this timeframe!
            live_adapt = compute_sl_adaptation_profile(prior_failures_seen, is_intraday)
            if live_adapt["penalize_counter_htf"]:
                if (cand_side == "BUY" and htf_bias == "BEARISH") or (cand_side == "SELL" and htf_bias == "BULLISH"):
                    sc = max(0, sc - 12)
            if live_adapt["tighten_rsi"]:
                if (cand_side == "BUY" and r_i > 60.5) or (cand_side == "SELL" and r_i < 39.5):
                    sc = max(0, sc - 8)
            if live_adapt["require_footprint_guard"]:
                if (cand_side == "BUY" and bar_delta_pct < 0) or (cand_side == "SELL" and bar_delta_pct > 0):
                    sc = max(0, sc - 8)

            # 9. LuxAlgo Vela (Premium/Discount + Smart Trail + Money Flow) & 7-Point Pullback/HTF/Footprint Gates!
            vela_mode_cand = "CONFIRMATION"
            if cand_side == "BUY":
                # Point #1 & #5: Reward Pullback-in-HTF-Uptrend; block/penalize counter-trend knife-catching unless extreme Contrarian+!
                contra_ok = (local_range_pct <= 20.0 and r_i <= 35.0 and r_i > r_prev and nison_hit is not None)
                if pit_htf_bull and dipped_bull_pb:
                    sc = min(100, sc + 8)
                    reasons_hit.append("7-Pt HTF Pullback Value Zone")
                elif not pit_htf_bull and not contra_ok:
                    sc = max(0, sc - 22)  # Point #5: Zero counter-HTF chasing!
                elif not dipped_bull_pb and not contra_ok:
                    sc = max(0, sc - 10)  # Point #1: Penalize chasing far above EMA21!

                # Point #6: Dealing Range Zone + Footprint Delta Confirmation
                if local_range_pct <= 45.0:
                    sc = min(100, sc + 4)
                    reasons_hit.append("Vela Discount Zone")
                elif local_range_pct >= 76.0:
                    sc = max(0, sc - 10)  # Never chase longs in Premium!
                if bar_delta_pct < 8.0 and not bar_buy_abs:
                    sc = max(0, sc - 8)

                if pit_htf_bull and dipped_bull_pb and local_range_pct <= 68.0:
                    vela_mode_cand = "CONFIRMATION+"
                elif contra_ok:
                    vela_mode_cand = "CONTRARIAN+"
            else:
                contra_ok = (local_range_pct >= 80.0 and r_i >= 65.0 and r_i < r_prev and nison_hit is not None)
                if pit_htf_bear and bounced_bear_pb:
                    sc = min(100, sc + 8)
                    reasons_hit.append("7-Pt HTF Pullback Value Zone")
                elif not pit_htf_bear and not contra_ok:
                    sc = max(0, sc - 22)  # Point #5: Zero counter-HTF chasing!
                elif not bounced_bear_pb and not contra_ok:
                    sc = max(0, sc - 10)  # Point #1: Penalize chasing far below EMA21!

                if local_range_pct >= 55.0:
                    sc = min(100, sc + 4)
                    reasons_hit.append("Vela Premium Zone")
                elif local_range_pct <= 24.0:
                    sc = max(0, sc - 10)  # Never chase shorts in Discount!
                if bar_delta_pct > -8.0 and not bar_sell_abs:
                    sc = max(0, sc - 8)

                if pit_htf_bear and bounced_bear_pb and local_range_pct >= 32.0:
                    vela_mode_cand = "CONFIRMATION+"
                elif contra_ok:
                    vela_mode_cand = "CONTRARIAN+"

            if (closed_end - i) <= 10:
                if bk_matched and pattern_dir == want_dir:
                    sc = max(0, min(100, sc + bk_delta))
                    if bk_delta >= 5:
                        reasons_hit.append(f"Bulkowski {bk_grade}")
                if bk_busted:
                    if ("LONG" in bk_busted and cand_side == "BUY") or ("SHORT" in bk_busted and cand_side == "SELL"):
                        sc = min(100, sc + 5)
                    else:
                        sc = max(0, sc - 8)
                if vl_avail:
                    if vl_trail_bias == want_dir and vl_bias == want_dir:
                        sc = min(100, sc + 4)
                    if vl_overflow:
                        if ("BULL_OVERFLOW" in vl_overflow and cand_side == "BUY") or ("BEAR_OVERFLOW" in vl_overflow and cand_side == "SELL"):
                            sc = max(0, sc - 6)

            if sc > best_score:
                best_score = sc
                best_side = cand_side
                best_reason = " + ".join(reasons_hit[:3]) if reasons_hit else "Nison + Bulkowski + Vela"
                best_vela_mode = vela_mode_cand
                best_nison_tag = nison_hit

        # Tier Gate: Primary > 84% (>=85%, priority >=90%), Alternate 75-84%, <75% rejected! NO DAILY LIMIT!
        if best_score < 75 or not best_side:
            i += 1
            continue

        # Compute live adapted SL ATR multiplier from prior SL-hit post-mortems (prevents repeating stop-hunts!)
        cur_adapt = compute_sl_adaptation_profile(prior_failures_seen, is_intraday)
        adapted_sl_mult = cur_adapt["adapted_sl_mult"]
        was_adapted = len(prior_failures_seen) > 0 and (
            adapted_sl_mult > cur_adapt["base_sl_mult"]
            or cur_adapt["penalize_counter_htf"]
            or cur_adapt["tighten_rsi"]
            or cur_adapt["require_footprint_guard"]
        )

        tier = "PRIMARY" if best_score >= 85 else "ALTERNATE"
        # Signal GIVEN time = exact closed-candle close timestamp when bot issues the signal (deterministic across all clocks!)
        given_ts = int(c["time"]) + tf_sec
        dt_given = datetime.datetime.fromtimestamp(given_ts, datetime.timezone.utc)
        is_today = (dt_given.year, dt_given.month, dt_given.day) == today_ymd

        side = best_side
        entry_mid = _r(c["close"], current_price)
        # 7-POINT UPGRADE #2: Structural Swing-Protected Stop-Loss (beyond 14-bar swing extreme + 0.75 ATR buffer!)
        if side == "BUY":
            sw_lo = min(b["low"] for b in candles[max(0, i - 14):i + 1])
            struct_risk = (entry_mid - sw_lo) + atr_i * 0.75
            risk = max(atr_i * adapted_sl_mult, min(atr_i * 3.15, struct_risk), entry_mid * (0.0014 if is_intraday else 0.004))
            band = risk * 0.14
            entry_zone = [_r(entry_mid - band, current_price), _r(entry_mid + band, current_price)]
            sl = _r(entry_mid - risk, current_price)
            # 7-POINT UPGRADE #3: Scaled High-WR TP1 (0.52R BE Lock) -> TP2 (1.25R) -> TP3 (2.15R) -> TP4 (3.15R >3:1 Runner)
            tp1 = _r(entry_mid + risk * 0.52, current_price)
            tp2 = _r(entry_mid + risk * 1.25, current_price)
            tp3 = _r(entry_mid + risk * 2.15, current_price)
            tp4 = _r(entry_mid + risk * 3.15, current_price)
        else:
            sw_hi = max(b["high"] for b in candles[max(0, i - 14):i + 1])
            struct_risk = (sw_hi - entry_mid) + atr_i * 0.75
            risk = max(atr_i * adapted_sl_mult, min(atr_i * 3.15, struct_risk), entry_mid * (0.0014 if is_intraday else 0.004))
            band = risk * 0.14
            entry_zone = [_r(entry_mid - band, current_price), _r(entry_mid + band, current_price)]
            sl = _r(entry_mid + risk, current_price)
            tp1 = _r(entry_mid - risk * 0.52, current_price)
            tp2 = _r(entry_mid - risk * 1.25, current_price)
            tp3 = _r(entry_mid - risk * 2.15, current_price)
            tp4 = _r(entry_mid - risk * 3.15, current_price)

        # Replay subsequent candles AFTER signal is given to track exact Entry Hit + TP1..TP4 Hit + SL FAIL timestamps!
        prog = {
            "entryHit": False,
            "tp1Hit": False,
            "tp2Hit": False,
            "tp3Hit": False,
            "tp4Hit": False,
            "slHit": False,
            "failed": False,
            "status": "ACTIVE",
        }
        lifecycle = {
            "given_ts": given_ts,
            "entry_hit_ts": None,
            "tp1_hit_ts": None,
            "tp2_hit_ts": None,
            "tp3_hit_ts": None,
            "tp4_hit_ts": None,
            "sl_hit_ts": None,
        }
        ez_lo, ez_hi = min(entry_zone), max(entry_zone)
        done_idx = closed_end
        entry_bar_idx = -1
        sl_bar_idx = None
        # Strict breach buffer: NEVER fail on an equal-price touch (price == SL)!
        sl_breach_eps = max(atr_i * 0.12, abs(entry_mid - sl) * 0.04)

        for j in range(i + 1, n):
            cj = candles[j]
            hi, lo, cl = cj["high"], cj["low"], cj["close"]
            is_live_bar = (j == closed_end)
            bar_ts = max(int(cj["time"]), given_ts)
            bar_close_ts = int(now_utc.timestamp()) if is_live_bar else max(int(cj["time"]) + tf_sec, bar_ts + 1)

            # 1. Check when Entry Point hits AFTER the signal was given
            if not prog["entryHit"]:
                if lo <= ez_hi and hi >= ez_lo:
                    prog["entryHit"] = True
                    lifecycle["entry_hit_ts"] = bar_ts
                    entry_bar_idx = j
                elif (side == "BUY" and cj["open"] <= ez_hi) or (side == "SELL" and cj["open"] >= ez_lo):
                    prog["entryHit"] = True
                    lifecycle["entry_hit_ts"] = bar_ts
                    entry_bar_idx = j
                else:
                    continue

            # 2. Track exact TP1 / TP2 / TP3 / TP4 hit times or REAL-TIME STRICT SL FAIL!
            #    - NEVER fail instantly on the entry bar from a wick/equal-SL touch!
            #    - NEVER fail when price merely EQUALS SL (must strictly break past SL or close beyond SL)!
            same_as_entry = (j == entry_bar_idx)
            if side == "BUY":
                if not prog["tp1Hit"]:
                    if same_as_entry:
                        sl_broken = (not is_live_bar) and (cl < sl - sl_breach_eps * 0.5)
                    elif is_live_bar:
                        sl_broken = (cl < sl - sl_breach_eps)
                    else:
                        sl_broken = (cl < sl) or (lo < sl - sl_breach_eps)
                    if sl_broken:
                        prog["slHit"] = True
                        prog["failed"] = True
                        prog["status"] = "FAILED"
                        lifecycle["sl_hit_ts"] = max(bar_close_ts, (lifecycle["entry_hit_ts"] or given_ts) + 1)
                        sl_bar_idx = j
                        done_idx = j
                        break
                if not prog["tp1Hit"] and hi >= tp1:
                    prog["tp1Hit"] = True
                    lifecycle["tp1_hit_ts"] = bar_ts
                if not prog["tp2Hit"] and hi >= tp2:
                    prog["tp2Hit"] = True
                    lifecycle["tp2_hit_ts"] = bar_ts
                if not prog["tp3Hit"] and hi >= tp3:
                    prog["tp3Hit"] = True
                    lifecycle["tp3_hit_ts"] = bar_ts
                if not prog["tp4Hit"] and hi >= tp4:
                    prog["tp4Hit"] = True
                    lifecycle["tp4_hit_ts"] = bar_ts
                    prog["status"] = "COMPLETED"
                    done_idx = j
                    break
                if prog["tp1Hit"] and not prog["tp3Hit"] and not same_as_entry and lo <= entry_mid:
                    prog["status"] = "BE_CLOSED"
                    done_idx = j
                    break
            else:
                if not prog["tp1Hit"]:
                    if same_as_entry:
                        sl_broken = (not is_live_bar) and (cl > sl + sl_breach_eps * 0.5)
                    elif is_live_bar:
                        sl_broken = (cl > sl + sl_breach_eps)
                    else:
                        sl_broken = (cl > sl) or (hi > sl + sl_breach_eps)
                    if sl_broken:
                        prog["slHit"] = True
                        prog["failed"] = True
                        prog["status"] = "FAILED"
                        lifecycle["sl_hit_ts"] = max(bar_close_ts, (lifecycle["entry_hit_ts"] or given_ts) + 1)
                        sl_bar_idx = j
                        done_idx = j
                        break
                if not prog["tp1Hit"] and lo <= tp1:
                    prog["tp1Hit"] = True
                    lifecycle["tp1_hit_ts"] = bar_ts
                if not prog["tp2Hit"] and lo <= tp2:
                    prog["tp2Hit"] = True
                    lifecycle["tp2_hit_ts"] = bar_ts
                if not prog["tp3Hit"] and lo <= tp3:
                    prog["tp3Hit"] = True
                    lifecycle["tp3_hit_ts"] = bar_ts
                if not prog["tp4Hit"] and lo <= tp4:
                    prog["tp4Hit"] = True
                    lifecycle["tp4_hit_ts"] = bar_ts
                    prog["status"] = "COMPLETED"
                    done_idx = j
                    break
                if prog["tp1Hit"] and not prog["tp3Hit"] and not same_as_entry and hi >= entry_mid:
                    prog["status"] = "BE_CLOSED"
                    done_idx = j
                    break

        # If signal FAILED by hitting SL first, diagnose EXACT failure reason & circumstances and feed into AI learner!
        failure_analysis = None
        if prog["failed"] and sl_bar_idx is not None:
            failure_analysis = diagnose_sl_failure(
                side=side,
                entry_mid=entry_mid,
                sl=sl,
                tp1=tp1,
                entry_idx=entry_bar_idx,
                sl_idx=sl_bar_idx,
                candles=candles,
                atr_at_entry=atr_i,
                rsi_at_entry=r_i,
                htf_bias=bar_htf_bias,
                ref_price=current_price,
            )

        if is_today:
            today_count += 1

        tp_hits_count = int(prog["tp1Hit"]) + int(prog["tp2Hit"]) + int(prog["tp3Hit"]) + int(prog["tp4Hit"])
        tp_ticks = "✓" * tp_hits_count
        dist_to_tp3_pct = (abs(tp3 - current_price) / max(current_price, 1e-6)) * 100.0
        approaching_tp3 = (current_price < tp3) if side == "BUY" else (current_price > tp3)
        almost_3_tps = (tp_hits_count >= 3) or (
            prog["tp2Hit"] and not prog["slHit"] and prog["status"] == "ACTIVE" and approaching_tp3 and dist_to_tp3_pct <= 0.45
        )

        # Exact Step-by-Step Trailing Stop-Loss (Trail SL) Prices for Every TP Stage!
        be_trail_sl = _r(entry_mid * (1.0005 if side == "BUY" else 0.9995), current_price)
        tp2_trail_sl = tp1
        tp3_trail_sl = tp2
        if prog["tp3Hit"] or prog["tp4Hit"]:
            cur_trail_sl = tp3_trail_sl
            trail_stage = "TP3_LOCK_TP2"
            trail_label = "TP3 HIT → TRAIL SL @ TP2"
            trail_active = True
        elif prog["tp2Hit"]:
            cur_trail_sl = tp2_trail_sl
            trail_stage = "TP2_LOCK_TP1"
            trail_label = "TP2 HIT → TRAIL SL @ TP1"
            trail_active = True
        elif prog["tp1Hit"]:
            cur_trail_sl = be_trail_sl
            trail_stage = "TP1_BE"
            trail_label = "TP1 HIT → TRAIL SL @ BE"
            trail_active = True
        else:
            cur_trail_sl = sl
            trail_stage = "INITIAL"
            trail_label = "On TP1 Hit → Move SL to BE"
            trail_active = False

        trail_sl_info = {
            "active": trail_active,
            "stage": trail_stage,
            "label": trail_label,
            "initial_sl": sl,
            "current_price": cur_trail_sl,
            "at_tp1": be_trail_sl,
            "at_tp2": tp2_trail_sl,
            "at_tp3": tp3_trail_sl,
        }

        sig_id = f"{symbol}-{timeframe.upper()}-{dt_given.strftime('%m%d-%H%M')}"
        sig_rec = {
            "has_active_signal": True,
            "tier": tier,
            "timeframe": timeframe,
            "status": prog["status"],
            "failed": prog["failed"],
            "failure_analysis": failure_analysis,
            "adapted_by_ai": was_adapted,
            "sl_atr_mult": adapted_sl_mult,
            "adaptation_note": cur_adapt["active_adaptations"][0] if was_adapted else None,
            "vela_mode": best_vela_mode,
            "nison_candle": best_nison_tag,
            "bulkowski_grade": bk_grade if bk_matched else None,
            "trail_sl": trail_sl_info,
            "signal_id": sig_id,
            "date_iso": dt_given.strftime("%Y-%m-%d"),
            "date_short": dt_given.strftime("%b %d"),
            "given_ts": given_ts,
            "locked_at_utc": dt_given.strftime("%b %d · %H:%M UTC"),
            "locked_timestamp": given_ts,
            "locked_price": entry_mid,
            "setup_score": best_score,
            "backtest_ratio": 0.0,
            "backtest_trades": 0,
            "backtest_promoted": False,
            "priority_label": "PRIORITY ≥90%" if best_score >= 90 else ("PRIMARY >84%" if best_score >= 85 else "ALT 75–84%"),
            "min_required_score": 85 if tier == "PRIMARY" else 75,
            "rsi_at_entry": round(r_i, 1),
            "reason_summary": best_reason,
            "progress": prog,
            "lifecycle": lifecycle,
            "tp_hits_count": tp_hits_count,
            "tp_ticks": tp_ticks,
            "almost_3_tps": almost_3_tps,
            "bars_ago": closed_end - i,
            "plan": {
                "title": f"{'PRIORITY ≥90%' if best_score >= 90 else ('PRIMARY' if tier == 'PRIMARY' else 'ALTERNATE')} ({best_score}%) · {timeframe.upper()} {side} (7-Pt Pullback)",
                "side": side,
                "tier": tier,
                "timeframe": timeframe,
                "setup_score": best_score,
                "strategy": "AUREUS 7-Point Pullback + Swing-SL + ADX + Nison/Bulkowski/Vela",
                "market_fit": f"{best_reason} · Swing SL {adapted_sl_mult}x ATR · TP1 0.52R BE Lock / TP4 3.15R",
                "entry_zone": entry_zone,
                "entry_mid": entry_mid,
                "stop_loss": sl,
                "trail_sl": trail_sl_info,
                "tp1": tp1,
                "tp2": tp2,
                "tp3": tp3,
                "tp4": tp4,
                "rr_tp1": 0.52,
                "rr_tp2": 1.25,
                "rr_tp3": 2.15,
                "rr_tp4": 3.15,
                "main_rr": 3.15,
                "invalidation": f"{timeframe.upper()} candle close {'below' if side == 'BUY' else 'above'} {sl} invalidates this setup.",
                "trigger": f"{best_reason} (RSI {r_i:.1f}). Book 50% at TP1 → Trail SL to {be_trail_sl} (BE); at TP2 → {tp2_trail_sl}; at TP3 → {tp3_trail_sl}.",
            },
        }
        signals_found.append(sig_rec)
        if failure_analysis is not None:
            prior_failures_seen.append(sig_rec)
        # Point #7: Selective cooldown (>= 8 bars) to prevent over-trading in the same leg
        cooldown_until = max(i + 8, done_idx + 2) if prog["status"] != "ACTIVE" else (i + 9)
        i = cooldown_until

    # Point #7: Compute real historical Backtest Win Ratio strictly on Primary A+ setups when >=3 exist!
    prim_resolved = [s for s in signals_found if s["tier"] == "PRIMARY" and (s["progress"]["tp1Hit"] or s["progress"]["slHit"])]
    all_resolved = [s for s in signals_found if s["progress"]["tp1Hit"] or s["progress"]["slHit"]]
    resolved = prim_resolved if len(prim_resolved) >= 3 else all_resolved
    wins = [s for s in resolved if s["progress"]["tp1Hit"]]
    if len(resolved) >= 2:
        tf_bt_ratio = round((len(wins) / len(resolved)) * 100.0, 1)
    else:
        val_tf = run_validator_backtest(candles, st_data, e21_arr, rsi_arr, is_intraday=is_intraday)
        tf_bt_ratio = float(val_tf.get("tp1_hit_rate_pct", 0.0))

    # Req #6: If a backtested trade has ratio > 85%, KEEP IT IN PRIMARY & prioritize it!
    for s in signals_found:
        s["backtest_ratio"] = tf_bt_ratio
        s["backtest_trades"] = len(resolved)
        if tf_bt_ratio > 85.0 and s["setup_score"] >= 75:
            s["backtest_promoted"] = True
            s["tier"] = "PRIMARY"
            s["plan"]["tier"] = "PRIMARY"
            s["priority_label"] = f"BT {tf_bt_ratio:.0f}% >85% PRIMARY"
            s["plan"]["title"] = f"BT {tf_bt_ratio:.0f}% PRIMARY ({s['setup_score']}%) · {timeframe.upper()} {s['plan']['side']} (7-Pt)"

    final_adapt_profile = compute_sl_adaptation_profile(prior_failures_seen, is_intraday)
    return signals_found, today_count, final_adapt_profile


def compute_deterministic_shared_signal(
    symbol: str,
    timeframe: str,
    candles: List[Dict[str, Any]],
    current_price: float,
    htf_bias: str = "NEUTRAL",
    htf_rsi: Optional[float] = None,
    sniper_gate: Optional[Dict[str, Any]] = None,
    pattern_info: Optional[Dict[str, Any]] = None,
    mtf_candles: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    mtf_trends: Optional[Dict[str, Any]] = None,
    order_flow: Optional[Dict[str, Any]] = None,
    footprint: Optional[Dict[str, Any]] = None,
    bulkowski: Optional[Dict[str, Any]] = None,
    vela: Optional[Dict[str, Any]] = None,
    max_daily_signals: int = 7,
):
    """
    Deterministic Global Shared Signal Bundle — QUALITY OVER QUANTITY (5 / 7 / 10 Top Signals / Day):
    - Strictly capped to max_daily_signals (5, 7, or 10 — default 7) highest-value setups per day!
    - Priority: PRIMARY >84% -> Backtest >85% -> Highest Backtest % -> CONFIRMATION+/CONTRARIAN+ -> Highest Score (>=90%)
    - Deduplicates same-direction signals firing within 25 minutes across adjacent timeframes.
    - Full Lifecycle History across all dates including FAILED (SL Hit) signals + Root Failure Reasons.
    """
    daily_cap = max_daily_signals if max_daily_signals in (5, 7, 10) else 7
    live_gate_score = int((sniper_gate or {}).get("confluence_score", 0))
    missing_checks = [c["label"] for c in (sniper_gate or {}).get("checks", []) if not c.get("passed")]
    pat_name = (pattern_info or {}).get("name", "Market Structure")
    pat_dir = (pattern_info or {}).get("direction", "NEUTRAL")
    pat_neck = (pattern_info or {}).get("neckline")

    # 1. Scan Active Timeframe
    tf_sigs, _, active_adapt = scan_timeframe_signals(
        symbol=symbol,
        timeframe=timeframe,
        candles=candles,
        current_price=current_price,
        htf_bias=htf_bias,
        htf_rsi=htf_rsi,
        pattern_dir=pat_dir,
        order_flow=order_flow,
        footprint=footprint,
        bulkowski=bulkowski,
        vela=vela,
    )

    # 2. Scan Multi-Timeframes (5m, 15m, 30m, 1h, 4h, 1d) into a raw candidate pool
    trend_lookup = {item["tf"]: item for item in (mtf_trends or {}).get("items", [])}
    raw_pool_map: Dict[str, Dict[str, Any]] = {}

    def _collect_raw(sigs_list: List[Dict[str, Any]]):
        for s in sigs_list:
            raw_pool_map[s["signal_id"]] = s

    _collect_raw(tf_sigs)

    scan_tfs = ["5m", "15m", "30m", "1h", "4h", "1d"]
    if mtf_candles:
        for mtf_k in scan_tfs:
            if mtf_k == timeframe:
                continue
            mc = mtf_candles.get(mtf_k) or []
            if len(mc) < 30:
                continue
            htf_key = "1h" if mtf_k in ("5m", "15m", "30m") else "1d"
            htf_item = trend_lookup.get(htf_key) or {}
            m_sigs, _, _ = scan_timeframe_signals(
                symbol=symbol,
                timeframe=mtf_k,
                candles=mc,
                current_price=current_price,
                htf_bias=htf_item.get("trend", "NEUTRAL"),
                htf_rsi=htf_item.get("rsi14"),
                pattern_dir=htf_item.get("trend", "NEUTRAL"),
                order_flow=order_flow,
                footprint=footprint,
                bulkowski=bulkowski,
                vela=vela,
            )
            _collect_raw(m_sigs)

    # 3. QUALITY OVER QUANTITY FILTER: Keep ONLY the top `daily_cap` (5, 7, or 10) MOST VALUABLE signals per day!
    tf_quality_rank = {"4h": 0, "1h": 1, "30m": 2, "15m": 3, "1d": 4, "5m": 5}

    def _quality_value_key(s: Dict[str, Any]):
        is_prim = 0 if s["tier"] == "PRIMARY" else 1
        bt = float(s.get("backtest_ratio", 0.0))
        bt_elite = 0 if bt > 85.0 else (1 if bt >= 75.0 else 2)
        vm = s.get("vela_mode", "CONFIRMATION")
        vm_rank = 0 if vm in ("CONFIRMATION+", "CONTRARIAN+") else 1
        sc = int(s.get("setup_score", 0))
        sc_tier = 0 if sc >= 90 else (1 if sc >= 85 else 2)
        tf_r = tf_quality_rank.get(s.get("timeframe", "15m"), 6)
        return (is_prim, bt_elite, vm_rank, sc_tier, -bt, -sc, tf_r, -s.get("given_ts", 0))

    now_utc_d = datetime.datetime.now(datetime.timezone.utc).date()
    yest_utc_d = now_utc_d - datetime.timedelta(days=1)
    today_iso = now_utc_d.strftime("%Y-%m-%d")

    raw_by_date: Dict[str, List[Dict[str, Any]]] = {}
    for s in raw_pool_map.values():
        d_iso = s.get("date_iso") or today_iso
        raw_by_date.setdefault(d_iso, []).append(s)

    date_pool_map: Dict[str, Dict[str, Any]] = {}
    active_signals_map: Dict[str, Dict[str, Any]] = {}
    hit_tp_map: Dict[str, Dict[str, Any]] = {}
    failed_map: Dict[str, Dict[str, Any]] = {}
    grouped_dates: Dict[str, List[Dict[str, Any]]] = {}

    for d_iso, day_cands in raw_by_date.items():
        ranked = sorted(day_cands, key=_quality_value_key)
        selected_day: List[Dict[str, Any]] = []
        for s in ranked:
            if len(selected_day) >= daily_cap:
                break
            # Deduplicate same-direction cluster firing within 25 minutes across adjacent TFs
            s_side = (s.get("plan") or {}).get("side")
            s_ts = int(s.get("given_ts", 0))
            is_dup = any(
                (x.get("plan") or {}).get("side") == s_side and abs(int(x.get("given_ts", 0)) - s_ts) <= 1500
                for x in selected_day
            )
            if is_dup:
                continue
            selected_day.append(s)

        grouped_dates[d_iso] = selected_day
        for s in selected_day:
            date_pool_map[s["signal_id"]] = s
            if s["progress"]["status"] == "ACTIVE":
                active_signals_map[s["signal_id"]] = s
            if s.get("tp_hits_count", 0) >= 1:
                hit_tp_map[s["signal_id"]] = s
            if s.get("failed") or s["progress"]["status"] == "FAILED":
                failed_map[s["signal_id"]] = s

    today_used = len(grouped_dates.get(today_iso, []))
    daily_quota = {
        "cap": daily_cap,
        "used_today": today_used,
        "remaining_today": max(0, daily_cap - today_used),
        "allowed_caps": [5, 7, 10],
        "quality_mode": f"TOP {daily_cap}/DAY QUALITY CAP",
    }

    def _priority_sort_key(s: Dict[str, Any]):
        st = s["progress"]["status"]
        st_rank = 0 if st == "ACTIVE" else (1 if st == "COMPLETED" else (2 if st == "BE_CLOSED" else 3))
        bt_top = 0 if s.get("backtest_ratio", 0.0) > 85.0 else 1
        sc = s.get("setup_score", 0)
        sc_tier = 0 if sc >= 90 else (1 if sc >= 85 else 2)
        return (
            st_rank,
            bt_top,
            0 if s["tier"] == "PRIMARY" else 1,
            sc_tier,
            -s.get("backtest_ratio", 0.0),
            -sc,
            -s.get("given_ts", 0),
        )

    # Cap active showcase to at most daily_cap top-quality setups (never flood with low-value signals!)
    all_signals = sorted(active_signals_map.values(), key=_priority_sort_key)[:daily_cap]

    # Full transparent Signal History across ALL available dates (each day capped to top `daily_cap` quality signals!)
    signal_history = sorted(
        date_pool_map.values(),
        key=lambda s: (-s.get("given_ts", 0), -s.get("setup_score", 0)),
    )[:300]

    failed_signals = sorted(
        failed_map.values(),
        key=lambda s: (-s.get("given_ts", 0), -s.get("setup_score", 0)),
    )[:100]

    signals_by_date: List[Dict[str, Any]] = []
    for d_iso in sorted(grouped_dates.keys(), reverse=True):
        d_sigs = sorted(
            grouped_dates[d_iso],
            key=lambda s: (-s.get("given_ts", 0), -s.get("tp_hits_count", 0), -s.get("setup_score", 0)),
        )[:daily_cap]
        if not d_sigs:
            continue
        short_lbl = d_sigs[0].get("date_short") or d_iso
        if d_iso == today_iso:
            d_label = f"Today ({short_lbl})"
        elif d_iso == yest_utc_d.strftime("%Y-%m-%d"):
            d_label = f"Yesterday ({short_lbl})"
        else:
            d_label = short_lbl
        signals_by_date.append({
            "date_iso": d_iso,
            "date_label": d_label,
            "count": len(d_sigs),
            "hit_count": sum(1 for x in d_sigs if x.get("tp_hits_count", 0) >= 1),
            "top3_count": sum(1 for x in d_sigs if x.get("tp_hits_count", 0) >= 3),
            "failed_count": sum(1 for x in d_sigs if x.get("failed") or x["progress"]["status"] == "FAILED"),
            "signals": d_sigs,
        })

    # Sort ALL TP-Hit signals by most TPs hit first (4/4 -> 3/4 -> 2/4 -> 1/4)
    hit_tp_signals = sorted(
        hit_tp_map.values(),
        key=lambda s: (
            -s.get("tp_hits_count", 0),
            0 if s.get("almost_3_tps") else 1,
            -s.get("backtest_ratio", 0.0),
            -s["setup_score"],
            -s.get("given_ts", 0),
        ),
    )[:60]

    top_hit_tp_signals = [
        s for s in hit_tp_signals
        if s.get("tp_hits_count", 0) >= 3 or s.get("almost_3_tps")
    ]

    # Pick #1 Primary (Backtest >85% TOP PRIORITY -> >=90% -> >84%)
    prim_all = [s for s in all_signals if s["tier"] == "PRIMARY"]
    if prim_all:
        primary_sig = dict(prim_all[0])
        primary_sig["daily_count"] = today_used
        primary_sig["daily_cap"] = daily_cap
        primary_sig["unlimited_signals"] = False
        primary_sig["shared_for_all_users"] = True
        primary_sig["watching_pattern"] = pat_name
        primary_sig["watching_direction"] = pat_dir
        primary_sig["watching_neckline"] = pat_neck
        primary_sig["missing_checks"] = []
    else:
        primary_sig = {
            "has_active_signal": False,
            "tier": "STANDBY",
            "timeframe": timeframe,
            "status": "NO_PRIMARY_BELOW_85",
            "signal_id": f"{symbol}-{timeframe.upper()}-STANDBY",
            "given_ts": int(datetime.datetime.now(datetime.timezone.utc).timestamp()),
            "locked_at_utc": f"STANDBY · {live_gate_score}% (Top {daily_cap}/Day Quality Gate)",
            "locked_timestamp": candles[-2]["time"] if len(candles) >= 2 else 0,
            "locked_price": None,
            "setup_score": live_gate_score,
            "backtest_ratio": 0.0,
            "min_required_score": 85,
            "watching_pattern": pat_name,
            "watching_direction": pat_dir,
            "watching_neckline": pat_neck,
            "missing_checks": missing_checks,
            "plan": None,
            "progress": {"entryHit": False, "tp1Hit": False, "tp2Hit": False, "tp3Hit": False, "tp4Hit": False, "slHit": False, "failed": False, "status": "STANDBY"},
            "lifecycle": {},
            "daily_count": today_used,
            "daily_cap": daily_cap,
            "unlimited_signals": False,
            "shared_for_all_users": True,
        }

    # Pick #1 Alternate (75%–84% band)
    alt_all = [s for s in all_signals if s["tier"] == "ALTERNATE"]
    if alt_all:
        alternate_sig = dict(alt_all[0])
        alternate_sig["daily_count"] = today_used
        alternate_sig["daily_cap"] = daily_cap
        alternate_sig["unlimited_signals"] = False
        alternate_sig["shared_for_all_users"] = True
    else:
        alternate_sig = None

    # Build global SL-adaptation summary across ALL studied failed signals (active TF + MTF)
    global_sl_adaptation = compute_sl_adaptation_profile(
        failed_signals,
        is_intraday=timeframe in ("1m", "5m", "15m", "30m", "1h"),
    )
    global_sl_adaptation["active_tf_sl_mult"] = active_adapt.get("adapted_sl_mult", global_sl_adaptation["adapted_sl_mult"])

    return primary_sig, alternate_sig, all_signals, hit_tp_signals, top_hit_tp_signals, signals_by_date, signal_history, failed_signals, global_sl_adaptation, daily_quota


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


def compute_fear_greed_index(
    symbol: str,
    is_gold: bool,
    crypto_fng: Optional[Dict[str, Any]],
    rsi_val: Optional[float],
    daily_rsi: Optional[float],
    candles: List[Dict[str, Any]],
    tickers: Dict[str, Any],
    macro: Dict[str, Any],
    news: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Computes a live 0-100 Fear & Greed Index tailored to the selected asset:
    - Crypto assets (BTCUSDT, ETCUSDT, etc.): Live Alternative.me Crypto Fear & Greed Index
      enriched with the coin's own RSI/24h momentum context (with local fallback if API unavailable).
    - GOLD (XAU/USD): Live Gold Fear & Greed Index derived from Gold RSI(14), 30D range position,
      news sentiment, and DXY/US10Y macro tailwinds.
    """
    def _classify(v: int) -> Tuple[str, str]:
        if v <= 24:
            return "EXTREME FEAR", "red"
        if v <= 44:
            return "FEAR", "orange"
        if v <= 55:
            return "NEUTRAL", "gold"
        if v <= 74:
            return "GREED", "green"
        return "EXTREME GREED", "emerald"

    if not is_gold:
        b_t = (tickers or {}).get("binance_futures") or (tickers or {}).get("binance_spot") or (tickers or {}).get("bybit_futures") or {}
        chg24 = float(b_t.get("change24h_pct") or 0.0)
        if crypto_fng and crypto_fng.get("available"):
            val = int(crypto_fng["value"])
            lbl, tone = _classify(val)
            delta = int(crypto_fng.get("delta") or 0)
            return {
                "value": val,
                "label": lbl,
                "tone": tone,
                "delta": delta,
                "title": f"{symbol.upper()} · CRYPTO FEAR & GREED INDEX",
                "source": crypto_fng.get("source", "Alternative.me Live"),
                "note": f"Market F&G: {val}/100 ({lbl}) · {symbol.upper()} 24h: {chg24:+.2f}% · RSI: {rsi_val if rsi_val is not None else '--'}",
            }
        r_comp = float(daily_rsi or rsi_val or 50.0)
        chg_comp = max(0.0, min(100.0, 50.0 + chg24 * 5.0))
        ns_comp = max(0.0, min(100.0, 50.0 + float((news or {}).get("sentiment_score") or 0.0) * 0.5))
        val = int(round(max(0.0, min(100.0, r_comp * 0.50 + chg_comp * 0.30 + ns_comp * 0.20))))
        lbl, tone = _classify(val)
        return {
            "value": val,
            "label": lbl,
            "tone": tone,
            "delta": 0,
            "title": f"{symbol.upper()} FEAR & GREED INDEX",
            "source": "Live Momentum & Sentiment",
            "note": f"{symbol.upper()} Sentiment: {val}/100 ({lbl}) · 24h: {chg24:+.2f}%",
        }

    r_comp = float(daily_rsi or rsi_val or 50.0)
    gf = (macro or {}).get("gold_fiat") or {}
    cur_p = candles[-1]["close"] if candles else (gf.get("price") or 0.0)
    hi30 = gf.get("high_30d") or (max(c["high"] for c in candles[-60:]) if candles else cur_p)
    lo30 = gf.get("low_30d") or (min(c["low"] for c in candles[-60:]) if candles else cur_p)
    rng_pct = ((cur_p - lo30) / max(hi30 - lo30, 1e-6)) * 100.0 if hi30 > lo30 else 50.0
    rng_pct = max(0.0, min(100.0, rng_pct))
    macro_comp = max(0.0, min(100.0, 50.0 + float((macro or {}).get("macro_score") or 0.0) * 0.45))
    news_comp = max(0.0, min(100.0, 50.0 + float((news or {}).get("sentiment_score") or 0.0) * 0.45))
    val = int(round(max(0.0, min(100.0, r_comp * 0.38 + rng_pct * 0.30 + macro_comp * 0.17 + news_comp * 0.15))))
    lbl, tone = _classify(val)
    return {
        "value": val,
        "label": lbl,
        "tone": tone,
        "delta": 0,
        "title": "GOLD FEAR & GREED INDEX (XAU/USD)",
        "source": "Gold RSI · Range · DXY · News",
        "note": f"Gold Sentiment: {val}/100 ({lbl}) · 30D Pos: {rng_pct:.0f}% · RSI: {rsi_val if rsi_val is not None else '--'}",
    }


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
    mtf_candles: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    order_flow: Optional[Dict[str, Any]] = None,
    crypto_fng: Optional[Dict[str, Any]] = None,
    daily_cap: int = 7,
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
    st_data = supertrend_calc(candles, period=10, multiplier=2.1 if is_intraday else 2.8)
    validator = run_validator_backtest(candles, st_data, e21_arr, rsi_arr, is_intraday=is_intraday)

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

    # Compute Outer-Envelope Trendline Context (core driver — NO VWAP / NO CHoCH-BOS dependency!)
    trendline_ctx = analyze_trendline_context(candles, atr_val, is_intraday=is_intraday)
    rsi_prev = rsi_arr[-2] if len(rsi_arr) >= 2 else rsi_val
    rsi_rising = (rsi_val is not None and rsi_prev is not None and rsi_val > rsi_prev)

    if is_intraday:
        # Intraday Trendline + EMA + 1H Anchor (45%) — ZERO VWAP dependency!
        tech_score = 0.0
        tech_score += trendline_ctx["score"] * 0.72  # up to +-43 from outer trendlines
        if ema9 and ema21:
            tech_score += 18 if current_price > ema9 > ema21 else (-18 if current_price < ema9 < ema21 else (7 if current_price > ema21 else -7))
        if ema50:
            tech_score += 14 if current_price > ema50 else -14
        if ema20_1h and ema50_1h:
            if current_price > ema20_1h > ema50_1h:
                tech_score += 25
            elif current_price < ema20_1h < ema50_1h:
                tech_score -= 25
            else:
                tech_score += 12 if current_price > ema20_1h else -12
        tech_score = max(-100.0, min(100.0, tech_score))

        # Pure RSI (14) Momentum + RSI Slope + 1H RSI (25%) — ZERO MACD / ZERO Stoch RSI!
        mom_score = 0.0
        if rsi_val is not None:
            if rsi_val >= 58:
                mom_score += 48
            elif rsi_val >= 51:
                mom_score += 22
            elif rsi_val <= 42:
                mom_score -= 48
            elif rsi_val <= 49:
                mom_score -= 22
            if rsi_prev is not None:
                mom_score += 22 if rsi_val > rsi_prev else (-22 if rsi_val < rsi_prev else 0)
        if rsi_1h is not None:
            mom_score += 30 if rsi_1h >= 53 else (-30 if rsi_1h <= 47 else (10 if rsi_1h >= 50 else -10))
        mom_score = max(-100.0, min(100.0, mom_score))

        weights = {"technical": 0.45, "momentum": 0.25, "macro_derivatives": 0.15, "news_sentiment": 0.15}
        composite = (
            tech_score * 0.45
            + mom_score * 0.25
            + macro_deriv_score * 0.15
            + news_score * 0.15
        )
    else:
        # Swing Trendline + EMA + Daily Anchor (40%)
        tech_score = 0.0
        tech_score += trendline_ctx["score"] * 0.65
        if ema20:
            tech_score += 18 if current_price > ema20 else -18
        if ema50:
            tech_score += 18 if current_price > ema50 else -18
        if ema20_d and ema50_d:
            if current_price > ema20_d > ema50_d:
                tech_score += 28
            elif current_price < ema20_d < ema50_d:
                tech_score -= 28
            else:
                tech_score += 10 if current_price > ema20_d else -10
        tech_score = max(-100.0, min(100.0, tech_score))

        # Pure RSI (14) + Daily RSI Momentum (20%)
        mom_score = 0.0
        if rsi_val is not None:
            if rsi_val >= 58:
                mom_score += 50
            elif rsi_val >= 51:
                mom_score += 22
            elif rsi_val <= 42:
                mom_score -= 50
            elif rsi_val <= 49:
                mom_score -= 22
            if rsi_prev is not None:
                mom_score += 20 if rsi_val > rsi_prev else (-20 if rsi_val < rsi_prev else 0)
        if rsi_d is not None:
            mom_score += 30 if rsi_d >= 52 else (-30 if rsi_d <= 48 else 0)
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
            "INTRADAY SELL BIAS (Short Resistance Trendline Rejections + Bearish RSI)"
            if is_intraday
            else "SELL / SHORT BIAS (Sell Resistance Trendline Rejections + Bearish RSI)"
        )
    elif composite >= 18:
        bias = "BULLISH"
        action_summary = (
            "INTRADAY BUY BIAS (Long Support Trendline Pullbacks + Bullish RSI)"
            if is_intraday
            else "BUY / LONG BIAS (Buy Support Trendline Pullbacks + Bullish RSI)"
        )
    else:
        bias = "NEUTRAL"
        action_summary = (
            "INTRADAY RANGE (Watch Outer Trendline Break & Retest + RSI Turn)"
            if is_intraday
            else "NEUTRAL / RANGE (Trade Trendline Extremes or Wait for Breakout)"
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

    # --- SUGGESTED TRADE PLANS (GG-SHOT INSPIRED: STRICTLY R:R > 3.0 ENFORCED!) ---
    if is_intraday:
        # Tight surgical 15m/5m/1m scalping SL so R:R > 3.2 is realistic & hits fast!
        scalp_atr = max(atr_val, current_price * 0.00085)
        sl_buffer = max(scalp_atr * 1.05, current_price * 0.00095)
        min_risk = max(scalp_atr * 0.85, current_price * 0.00085)
        confirm_tf = "1m/5m" if timeframe in ("1m", "5m") else "5m/15m"
        inv_tf = "15m"
        mode_tag = f"GG-Pro {timeframe.upper()} Scalp"
    else:
        swing_atr = max(daily_atr or atr_val, current_price * 0.007)
        sl_buffer = max(atr_val * 1.25, swing_atr * 0.48)
        min_risk = current_price * 0.0028
        confirm_tf = "1H/4H"
        inv_tf = "Daily"
        mode_tag = "GG-Pro Swing"

    if bias == "BEARISH" or (bias == "NEUTRAL" and composite < 0):
        if is_intraday:
            anchor_sell = min(r1, current_price + scalp_atr * 0.55)
            entry_low = _r(max(current_price, anchor_sell - scalp_atr * 0.22), current_price)
            entry_high = _r(anchor_sell + scalp_atr * 0.18, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(entry_mid + sl_buffer, current_price)
            risk = max(sl_price - entry_mid, min_risk)
            # Strict > 3.0 R:R ladder (TP1 = 1.5R BE Lock, TP2 = 2.5R, TP3 = 3.5R Main Target, TP4 = 4.6R Runner)
            tp1 = _r(entry_mid - risk * 1.5, current_price)
            tp2 = _r(entry_mid - risk * 2.5, current_price)
            tp3 = _r(entry_mid - risk * 3.5, current_price)
            tp4 = _r(entry_mid - risk * 4.6, current_price)
        else:
            entry_low = _r(r1 - sl_buffer * 0.25, current_price)
            entry_high = _r(r1 + sl_buffer * 0.20, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(max(entry_high + sl_buffer * 0.75, r1 + sl_buffer), current_price)
            risk = max(sl_price - entry_mid, min_risk)

            tp1 = _r(min(s1, entry_mid - risk * 1.5), current_price)
            tp2 = _r(min(s2, entry_mid - risk * 2.5), current_price)
            tp3 = _r(min(s3, entry_mid - risk * 3.5), current_price)
            if (entry_mid - tp1) / risk < 1.5:
                tp1 = _r(entry_mid - risk * 1.5, current_price)
            if (entry_mid - tp2) / risk < 2.5:
                tp2 = _r(entry_mid - risk * 2.5, current_price)
            if (entry_mid - tp3) / risk < 3.4:
                tp3 = _r(entry_mid - risk * 3.5, current_price)
            tp4 = _r(min(entry_mid - risk * 4.6, tp3 - risk * 1.1), current_price)

        rr3_val = round((entry_mid - tp3) / risk, 2)
        primary_plan = {
            "title": f"{mode_tag}: Sell / Short (R:R {rr3_val}:1)",
            "side": "SELL",
            "strategy": "GG-Pro (Supertrend + VWAP + Stoch RSI)",
            "market_fit": f"{mode_tag} · Strict R:R > 3:1 · Move SL to BE at TP1",
            "entry_zone": [entry_low, entry_high],
            "entry_mid": entry_mid,
            "stop_loss": sl_price,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "tp4": tp4,
            "rr_tp1": round((entry_mid - tp1) / risk, 2),
            "rr_tp2": round((entry_mid - tp2) / risk, 2),
            "rr_tp3": rr3_val,
            "rr_tp4": round((entry_mid - tp4) / risk, 2),
            "main_rr": rr3_val,
            "invalidation": f"{inv_tf} candle close above {sl_price} invalidates this setup.",
            "trigger": (
                f"Supertrend Red + {confirm_tf} rejection / Stoch RSI cross down near {entry_mid}. Book 35% at TP1 & move SL to Breakeven."
            ),
        }

        bd_entry = _r((current_price - scalp_atr * 0.30) if is_intraday else (s1 - sl_buffer * 0.15), current_price)
        bd_sl = _r(bd_entry + sl_buffer, current_price)
        bd_risk = max(bd_sl - bd_entry, min_risk)
        bd_tp1 = _r(bd_entry - bd_risk * 1.5, current_price)
        bd_tp2 = _r(bd_entry - bd_risk * 2.5, current_price)
        bd_tp3 = _r(bd_entry - bd_risk * 3.5, current_price)
        bd_tp4 = _r(bd_entry - bd_risk * 4.6, current_price)

        alt_plan = {
            "title": f"{mode_tag}: Breakdown Short (R:R 3.5:1)",
            "side": "SELL",
            "strategy": "GG-Pro Breakdown",
            "market_fit": f"{mode_tag} · Strict R:R > 3:1 Momentum Breakdown",
            "entry_zone": [_r(bd_entry - sl_buffer * 0.15, current_price), bd_entry],
            "entry_mid": bd_entry,
            "stop_loss": bd_sl,
            "tp1": bd_tp1,
            "tp2": bd_tp2,
            "tp3": bd_tp3,
            "tp4": bd_tp4,
            "rr_tp1": round((bd_entry - bd_tp1) / bd_risk, 2),
            "rr_tp2": round((bd_entry - bd_tp2) / bd_risk, 2),
            "rr_tp3": round((bd_entry - bd_tp3) / bd_risk, 2),
            "rr_tp4": round((bd_entry - bd_tp4) / bd_risk, 2),
            "main_rr": round((bd_entry - bd_tp3) / bd_risk, 2),
            "invalidation": f"Fast reclaim back above {bd_sl} flags a stop-hunt fakeout.",
            "trigger": f"Enter after a confirmed {'5m/15m' if is_intraday else '4H'} candle closes below {bd_entry}.",
        }
    else:
        if is_intraday:
            anchor_buy = max(s1, current_price - scalp_atr * 0.55)
            entry_high = _r(min(current_price, anchor_buy + scalp_atr * 0.22), current_price)
            entry_low = _r(anchor_buy - scalp_atr * 0.18, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(entry_mid - sl_buffer, current_price)
            risk = max(entry_mid - sl_price, min_risk)
            tp1 = _r(entry_mid + risk * 1.5, current_price)
            tp2 = _r(entry_mid + risk * 2.5, current_price)
            tp3 = _r(entry_mid + risk * 3.5, current_price)
            tp4 = _r(entry_mid + risk * 4.6, current_price)
        else:
            entry_low = _r(s1 - sl_buffer * 0.20, current_price)
            entry_high = _r(s1 + sl_buffer * 0.25, current_price)
            entry_mid = _r((entry_low + entry_high) / 2.0, current_price)
            sl_price = _r(min(entry_low - sl_buffer * 0.75, s1 - sl_buffer), current_price)
            risk = max(entry_mid - sl_price, min_risk)

            tp1 = _r(max(r1, entry_mid + risk * 1.5), current_price)
            tp2 = _r(max(r2, entry_mid + risk * 2.5), current_price)
            tp3 = _r(max(r3, entry_mid + risk * 3.5), current_price)
            if (tp1 - entry_mid) / risk < 1.5:
                tp1 = _r(entry_mid + risk * 1.5, current_price)
            if (tp2 - entry_mid) / risk < 2.5:
                tp2 = _r(entry_mid + risk * 2.5, current_price)
            if (tp3 - entry_mid) / risk < 3.4:
                tp3 = _r(entry_mid + risk * 3.5, current_price)
            tp4 = _r(max(entry_mid + risk * 4.6, tp3 + risk * 1.1), current_price)

        rr3_val = round((tp3 - entry_mid) / risk, 2)
        primary_plan = {
            "title": f"{mode_tag}: Buy / Long (R:R {rr3_val}:1)",
            "side": "BUY",
            "strategy": "GG-Pro (Supertrend + VWAP + Stoch RSI)",
            "market_fit": f"{mode_tag} · Strict R:R > 3:1 · Move SL to BE at TP1",
            "entry_zone": [entry_low, entry_high],
            "entry_mid": entry_mid,
            "stop_loss": sl_price,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "tp4": tp4,
            "rr_tp1": round((tp1 - entry_mid) / risk, 2),
            "rr_tp2": round((tp2 - entry_mid) / risk, 2),
            "rr_tp3": rr3_val,
            "rr_tp4": round((tp4 - entry_mid) / risk, 2),
            "main_rr": rr3_val,
            "invalidation": f"{inv_tf} candle close below {sl_price} invalidates this setup.",
            "trigger": (
                f"Supertrend Green + {confirm_tf} bounce / Stoch RSI cross up near {entry_mid}. Book 35% at TP1 & move SL to Breakeven."
            ),
        }

        bo_entry = _r((current_price + scalp_atr * 0.30) if is_intraday else (r1 + sl_buffer * 0.15), current_price)
        bo_sl = _r(bo_entry - sl_buffer, current_price)
        bo_risk = max(bo_entry - bo_sl, min_risk)
        bo_tp1 = _r(bo_entry + bo_risk * 1.5, current_price)
        bo_tp2 = _r(bo_entry + bo_risk * 2.5, current_price)
        bo_tp3 = _r(bo_entry + bo_risk * 3.5, current_price)
        bo_tp4 = _r(bo_entry + bo_risk * 4.6, current_price)

        alt_plan = {
            "title": f"{mode_tag}: Breakout Long (R:R 3.5:1)",
            "side": "BUY",
            "strategy": "GG-Pro Breakout",
            "market_fit": f"{mode_tag} · Strict R:R > 3:1 Momentum Breakout",
            "entry_zone": [bo_entry, _r(bo_entry + sl_buffer * 0.15, current_price)],
            "entry_mid": bo_entry,
            "stop_loss": bo_sl,
            "tp1": bo_tp1,
            "tp2": bo_tp2,
            "tp3": bo_tp3,
            "tp4": bo_tp4,
            "rr_tp1": round((bo_tp1 - bo_entry) / bo_risk, 2),
            "rr_tp2": round((bo_tp2 - bo_entry) / bo_risk, 2),
            "rr_tp3": round((bo_tp3 - bo_entry) / bo_risk, 2),
            "rr_tp4": round((bo_tp4 - bo_entry) / bo_risk, 2),
            "main_rr": round((bo_tp3 - bo_entry) / bo_risk, 2),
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
        "supertrend": st_data["series"],
    }

    reasons = []
    if is_intraday:
        reasons.append(f"Session: {intraday_ctx['session']['session_name']} ({intraday_ctx['session']['quality']}) — {intraday_ctx['session']['advice']}")
        reasons.append(f"Outer Trendlines ({timeframe.upper()}): {trendline_ctx['direction']} ({trendline_ctx['detail']}).")
        if ema20_1h and ema50_1h:
            pos1h = "above" if current_price > ema20_1h else "below"
            reasons.append(f"1H Anchor Trend: Price trades {pos1h} 1H EMA20 ({_r(ema20_1h, current_price)}) & EMA50 ({_r(ema50_1h, current_price)}).")
        if rsi_val is not None:
            reasons.append(f"RSI Momentum: {timeframe.upper()} RSI(14) at {rsi_val} ({'Rising' if rsi_rising else 'Falling'}) · 1H RSI: {rsi_1h}.")
    else:
        reasons.append(f"Outer Trendlines ({timeframe.upper()}): {trendline_ctx['direction']} ({trendline_ctx['detail']}).")
        if ema20_d and ema50_d:
            pos = "below" if current_price < ema20_d else "above"
            reasons.append(f"Daily Trend: Price ({_r(current_price, current_price)}) trades {pos} Daily EMA20 ({_r(ema20_d, current_price)}) & EMA50 ({_r(ema50_d, current_price)}).")
        if rsi_val is not None:
            reasons.append(f"RSI Momentum: {timeframe.upper()} RSI(14) at {rsi_val} ({'Rising' if rsi_rising else 'Falling'}) · Daily RSI: {rsi_d}.")
        if is_gold and macro.get("notes"):
            reasons.extend(macro["notes"][:2])

    if news.get("counts", {}).get("total", 0) > 0:
        c = news["counts"]
        reasons.append(
            f"Public News Sentiment is {news['sentiment_label']} ({news['sentiment_score']:+.1f}): "
            f"{c['bearish']} bearish vs {c['bullish']} bullish headlines ({c['high_impact']} high-impact)."
        )

    # Visual Chart Patterns (Accurate Prior-Trend Double Top/Bottom, Flags, Pennants, Harmonics, Trendlines)
    pattern_data = detect_chart_patterns_and_structure(
        candles=candles,
        current_price=current_price,
        bias=bias,
        primary_plan=primary_plan,
        is_intraday=is_intraday,
    )

    # Full 30+ Candlestick Patterns, Trendline Breakout & Retest, MTF Demand/Supply & Trendline+RSI Gate (85%+ Primary / 75-84% Alternate)
    candle_pats = detect_candlestick_patterns(candles, lookback=10)
    piv_recent = candles[-80:] if len(candles) > 80 else candles
    piv_h, piv_l = _extract_pivots(piv_recent, window=3 if is_intraday else 4)
    retest_info = detect_breakout_and_retest(piv_recent, piv_h, piv_l, atr_val)

    mtf_zones = {
        "active": detect_supply_demand_and_fvg(candles, timeframe.upper()),
        "h1": detect_supply_demand_and_fvg(anchor_1h, "1H"),
        "d1": detect_supply_demand_and_fvg(daily_candles, "1D"),
    }

    htf_rsi_val = rsi_1h if is_intraday else rsi_d
    sniper_gate = evaluate_sniper_confluence(
        bias=bias,
        pattern_info=pattern_data.get("pattern", {}),
        candle_pats=candle_pats,
        retest_info=retest_info,
        mtf_zones=mtf_zones,
        supertrend_dir="BULL" if st_data.get("direction") == 1 else "BEAR",
        main_rr=primary_plan.get("rr_tp3", 3.5),
        validator_score=validator.get("score", 65),
        trendline_info=trendline_ctx,
        rsi_info={"rsi": rsi_val, "htf_rsi": htf_rsi_val, "rising": rsi_rising},
    )

    # Compute Multi-Timeframe Trends (Daily, 4H, 1H, 30m, 15m, 5m) powered by Trendline + RSI
    effective_mtf = dict(mtf_candles or {})
    effective_mtf.setdefault(timeframe, candles)
    effective_mtf.setdefault("1h", anchor_1h)
    effective_mtf.setdefault("1d", daily_candles)
    mtf_trends = compute_mtf_trends(effective_mtf, current_price)

    # Compute Higher-TF directional bias (1H for Intraday, 1D for Swing)
    htf_bias = "NEUTRAL"
    if is_intraday and ema20_1h and ema50_1h:
        if current_price > ema20_1h and ema20_1h > ema50_1h:
            htf_bias = "BULLISH"
        elif current_price < ema20_1h and ema20_1h < ema50_1h:
            htf_bias = "BEARISH"
    elif (not is_intraday) and ema20_d and ema50_d:
        if current_price > ema20_d and ema20_d > ema50_d:
            htf_bias = "BULLISH"
        elif current_price < ema20_d and ema20_d < ema50_d:
            htf_bias = "BEARISH"

    # Analyze Institutional Volume Footprint Chart (Bid/Ask Delta, CVD, Absorption, Stacked Imbalances, Ladder)
    footprint_data = analyze_footprint_chart(
        candles=candles,
        order_flow=order_flow,
        current_price=current_price,
    )

    # Compute LuxAlgo Vela Institutional Confluence (Smart Trail + Premium/Discount + EQH/EQL + Money Flow / HyperWave)
    vela_data = compute_luxalgo_vela_confluence(
        candles=candles,
        current_price=current_price,
        htf_bias=htf_bias,
        rsi_val=rsi_val,
        nison_info=candle_pats,
    )
    chart_indicators["smart_trail"] = vela_data.get("smart_trail_series", [])
    bulkowski_data = pattern_data.get("bulkowski") or {"matched": False, "reliability_grade": "NEUTRAL"}

    institutional_study = {
        "nison": {
            "latest": candle_pats.get("latest"),
            "bias": candle_pats.get("bias", "NEUTRAL"),
            "has_confirmation": candle_pats.get("has_confirmation", False),
            "volume_confirmed": candle_pats.get("volume_confirmed", False),
            "windows": candle_pats.get("windows", []),
            "spring_upthrust": candle_pats.get("spring_upthrust"),
            "stop_anchor": candle_pats.get("stop_anchor"),
            "nison_score": candle_pats.get("nison_score", 0),
            "summary": candle_pats.get("summary", ""),
        },
        "bulkowski": bulkowski_data,
        "vela": {k: v for k, v in vela_data.items() if k != "smart_trail_series"},
    }

    # Compute Live Asset-Specific Fear & Greed Index (0-100)
    fear_greed = compute_fear_greed_index(
        symbol=symbol.upper(),
        is_gold=is_gold,
        crypto_fng=crypto_fng,
        rsi_val=rsi_val,
        daily_rsi=rsi_d,
        candles=candles,
        tickers=tickers,
        macro=macro,
        news=news,
    )

    # Compute Deterministic Global Signals: Quality-Capped (5 / 7 / 10 Top Signals / Day — Focus on Quality!)
    (
        shared_signal,
        alternate_signal,
        all_signals,
        hit_tp_signals,
        top_hit_tp_signals,
        signals_by_date,
        signal_history,
        failed_signals,
        sl_adaptation,
        daily_quota,
    ) = compute_deterministic_shared_signal(
        symbol=symbol.upper(),
        timeframe=timeframe,
        candles=candles,
        current_price=current_price,
        htf_bias=htf_bias,
        htf_rsi=htf_rsi_val,
        sniper_gate=sniper_gate,
        pattern_info=pattern_data.get("pattern", {}),
        mtf_candles=effective_mtf,
        mtf_trends=mtf_trends,
        order_flow=order_flow,
        footprint=footprint_data,
        bulkowski=bulkowski_data,
        vela=vela_data,
        max_daily_signals=daily_cap,
    )
    official_plan = shared_signal["plan"]
    alternate_plan = alternate_signal["plan"] if alternate_signal else None

    # Merge top candlestick confirmation markers onto the chart cleanly
    if candle_pats.get("markers"):
        existing_times = {m["time"] for m in pattern_data.get("markers", [])}
        merged = list(pattern_data.get("markers", []))
        for cm in candle_pats["markers"]:
            if cm["time"] not in existing_times:
                merged.append(cm)
        merged.sort(key=lambda m: m["time"])
        pattern_data["markers"] = merged[-16:]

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
            "supertrend_level": st_data.get("level"),
            "supertrend_dir": "BULL" if st_data.get("direction") == 1 else "BEAR",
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
            "primary": official_plan,
            "alternate": alternate_plan,
        },
        "shared_signal": shared_signal,
        "alternate_signal": alternate_signal,
        "all_signals": all_signals,
        "hit_tp_signals": hit_tp_signals,
        "top_hit_tp_signals": top_hit_tp_signals,
        "signals_by_date": signals_by_date,
        "signal_history": signal_history,
        "failed_signals": failed_signals,
        "order_flow": order_flow or {"available": False},
        "footprint": footprint_data,
        "sl_adaptation": sl_adaptation,
        "institutional_study": institutional_study,
        "fear_greed": fear_greed,
        "daily_quota": daily_quota,
        "unlimited_signals": False,
        "mtf_trends": mtf_trends,
        "trendline_context": trendline_ctx,
        "patterns": pattern_data,
        "validator": validator,
        "sniper": {
            "gate": sniper_gate,
            "candlestick_patterns": candle_pats,
            "breakout_retest": retest_info,
            "mtf_zones": mtf_zones,
        },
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

        tp1 = _r(min(tp1_cand, entry_price - risk_dist * 1.5), cur)
        tp2 = _r(min(tp2_cand, entry_price - risk_dist * 2.5), cur)
        tp3 = _r(min(tp3_cand, entry_price - risk_dist * 3.5), cur)
        if (entry_price - tp1) / risk_dist < 1.5:
            tp1 = _r(entry_price - risk_dist * 1.5, cur)
        if (entry_price - tp2) / risk_dist < 2.5:
            tp2 = _r(entry_price - risk_dist * 2.5, cur)
        if (entry_price - tp3) / risk_dist < 3.4:
            tp3 = _r(entry_price - risk_dist * 3.5, cur)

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

        tp1 = _r(max(tp1_cand, entry_price + risk_dist * 1.5), cur)
        tp2 = _r(max(tp2_cand, entry_price + risk_dist * 2.5), cur)
        tp3 = _r(max(tp3_cand, entry_price + risk_dist * 3.5), cur)
        if (tp1 - entry_price) / risk_dist < 1.5:
            tp1 = _r(entry_price + risk_dist * 1.5, cur)
        if (tp2 - entry_price) / risk_dist < 2.5:
            tp2 = _r(entry_price + risk_dist * 2.5, cur)
        if (tp3 - entry_price) / risk_dist < 3.4:
            tp3 = _r(entry_price + risk_dist * 3.5, cur)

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
