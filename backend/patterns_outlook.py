"""
Visual Chart Pattern Recognition, Smart-Money Structure (HH/HL/LH/LL, BOS, CHoCH),
Drawable Pattern Geometries (Head & Shoulders, Double Top/Bottom, Wedges, Channels),
Projected Trajectory Arrow, Template-Style Market Outlook Report, and Post-TP Lifecycle.
"""

import datetime
import math
from typing import Any, Dict, List, Optional, Tuple
from backend.sniper_engine import detect_extended_chart_and_harmonic_patterns


def _dec(p: float) -> int:
    if p >= 100:
        return 2
    if p >= 1:
        return 4
    return 6


def _r(val: float, ref: float) -> float:
    return round(val, _dec(ref))


def _fmt(val: float, ref: float) -> str:
    d = _dec(ref)
    return f"{val:,.{d}f}"


def _extract_pivots(candles: List[Dict[str, Any]], window: int = 4) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    highs: List[Dict[str, Any]] = []
    lows: List[Dict[str, Any]] = []
    n = len(candles)
    for i in range(window, n - window):
        h_win = [candles[j]["high"] for j in range(i - window, i + window + 1)]
        l_win = [candles[j]["low"] for j in range(i - window, i + window + 1)]
        if candles[i]["high"] == max(h_win):
            # Avoid consecutive identical pivots
            if not highs or (i - highs[-1]["idx"]) >= window:
                highs.append({"idx": i, "time": candles[i]["time"], "price": candles[i]["high"]})
        if candles[i]["low"] == min(l_win):
            if not lows or (i - lows[-1]["idx"]) >= window:
                lows.append({"idx": i, "time": candles[i]["time"], "price": candles[i]["low"]})
    return highs, lows


def detect_chart_patterns_and_structure(
    candles: List[Dict[str, Any]],
    current_price: float,
    bias: str,
    primary_plan: Dict[str, Any],
    is_intraday: bool,
) -> Dict[str, Any]:
    """
    Detects:
    1. Smart-Money Structure Markers (HH, LH, HL, LL, BOS, CHoCH, Liquidity Sweep)
    2. Visual Chart Pattern (Head & Shoulders / Inverse H&S / Double Top / Double Bottom /
       Rising-Falling Wedge / Descending-Ascending Channel) with exact drawable line segments
    3. Projected Scenario Trajectory Path forward from the latest candle
    """
    recent = candles[-140:] if len(candles) > 140 else list(candles)
    if len(recent) < 25:
        return {
            "pattern": {"name": "Consolidation", "direction": bias, "confidence": 55, "summary": "Insufficient candles for geometric pattern."},
            "markers": [],
            "shapes": [],
            "projected_path": [],
            "structure_events": [],
        }

    window = 3 if is_intraday else 4
    highs, lows = _extract_pivots(recent, window=window)

    markers: List[Dict[str, Any]] = []
    structure_events: List[Dict[str, Any]] = []

    # 1. Label recent Swing Highs (HH / LH) and Swing Lows (HL / LL)
    for k in range(max(1, len(highs) - 5), len(highs)):
        prev_h = highs[k - 1]
        cur_h = highs[k]
        tag = "HH" if cur_h["price"] > prev_h["price"] else "LH"
        markers.append({
            "time": cur_h["time"],
            "position": "aboveBar",
            "color": "#10b981" if tag == "HH" else "#f87171",
            "shape": "circle",
            "text": tag,
        })

    for k in range(max(1, len(lows) - 5), len(lows)):
        prev_l = lows[k - 1]
        cur_l = lows[k]
        tag = "HL" if cur_l["price"] > prev_l["price"] else "LL"
        markers.append({
            "time": cur_l["time"],
            "position": "belowBar",
            "color": "#34d399" if tag == "HL" else "#ef4444",
            "shape": "circle",
            "text": tag,
        })

    # 2. Detect BOS (Break of Structure) and CHoCH (Change of Character)
    last_trend = None
    if len(highs) >= 2 and len(lows) >= 2:
        # Check breaks of recent swing highs/lows
        for h_piv in highs[-3:]:
            for j in range(h_piv["idx"] + 2, len(recent)):
                if recent[j]["close"] > h_piv["price"]:
                    ev_type = "CHoCH ▲" if last_trend == "BEAR" else "BOS ▲"
                    last_trend = "BULL"
                    markers.append({
                        "time": recent[j]["time"],
                        "position": "belowBar",
                        "color": "#10b981",
                        "shape": "arrowUp",
                        "text": ev_type,
                    })
                    structure_events.append({
                        "type": ev_type,
                        "direction": "BULLISH",
                        "price": _r(recent[j]["close"], current_price),
                        "broken_level": _r(h_piv["price"], current_price),
                    })
                    break

        for l_piv in lows[-3:]:
            for j in range(l_piv["idx"] + 2, len(recent)):
                if recent[j]["close"] < l_piv["price"]:
                    ev_type = "CHoCH ▼" if last_trend == "BULL" else "BOS ▼"
                    last_trend = "BEAR"
                    markers.append({
                        "time": recent[j]["time"],
                        "position": "aboveBar",
                        "color": "#ef4444",
                        "shape": "arrowDown",
                        "text": ev_type,
                    })
                    structure_events.append({
                        "type": ev_type,
                        "direction": "BEARISH",
                        "price": _r(recent[j]["close"], current_price),
                        "broken_level": _r(l_piv["price"], current_price),
                    })
                    break

    # 3. Detect recent Liquidity Sweeps (wick pierces prior pivot & rejects strongly)
    if highs:
        ref_h = highs[-1]
        for j in range(ref_h["idx"] + 2, len(recent)):
            c = recent[j]
            if c["high"] > ref_h["price"] and c["close"] < ref_h["price"] and (c["high"] - max(c["open"], c["close"])) > abs(c["close"] - c["open"]) * 0.8:
                markers.append({
                    "time": c["time"],
                    "position": "aboveBar",
                    "color": "#f5b942",
                    "shape": "arrowDown",
                    "text": "SWEEP ▼",
                })
                break
    if lows:
        ref_l = lows[-1]
        for j in range(ref_l["idx"] + 2, len(recent)):
            c = recent[j]
            if c["low"] < ref_l["price"] and c["close"] > ref_l["price"] and (min(c["open"], c["close"]) - c["low"]) > abs(c["close"] - c["open"]) * 0.8:
                markers.append({
                    "time": c["time"],
                    "position": "belowBar",
                    "color": "#22d3ee",
                    "shape": "arrowUp",
                    "text": "SWEEP ▲",
                })
                break

    # 4. Geometric Chart Pattern Recognition + Drawable Shapes
    shapes: List[Dict[str, Any]] = []
    pattern_info: Optional[Dict[str, Any]] = None

    # 4A. Head & Shoulders (Bearish)
    if len(highs) >= 3 and len(lows) >= 2:
        ls, hd, rs = highs[-3], highs[-2], highs[-1]
        # Find troughs between ls-hd and hd-rs
        t1_list = [l for l in lows if ls["idx"] < l["idx"] < hd["idx"]]
        t2_list = [l for l in lows if hd["idx"] < l["idx"] < rs["idx"]]
        if t1_list and t2_list:
            t1 = min(t1_list, key=lambda x: x["price"])
            t2 = min(t2_list, key=lambda x: x["price"])
            shoulder_diff = abs(ls["price"] - rs["price"]) / hd["price"]
            if hd["price"] > ls["price"] * 1.002 and hd["price"] > rs["price"] * 1.002 and shoulder_diff <= 0.025:
                pattern_info = {
                    "name": "Head & Shoulders (Bearish Reversal)",
                    "direction": "BEARISH",
                    "confidence": 82,
                    "neckline": _r((t1["price"] + t2["price"]) / 2.0, current_price),
                    "summary": (
                        f"Left Shoulder ({_fmt(ls['price'], current_price)}), higher Head ({_fmt(hd['price'], current_price)}), "
                        f"and lower Right Shoulder ({_fmt(rs['price'], current_price)}) with Neckline near {_fmt((t1['price']+t2['price'])/2, current_price)} — classic bearish reversal structure."
                    ),
                }
                shapes.append({
                    "name": "H&S Contour",
                    "color": "#f59e0b",
                    "style": "solid",
                    "width": 2,
                    "points": [
                        {"time": ls["time"], "value": _r(ls["price"], current_price)},
                        {"time": t1["time"], "value": _r(t1["price"], current_price)},
                        {"time": hd["time"], "value": _r(hd["price"], current_price)},
                        {"time": t2["time"], "value": _r(t2["price"], current_price)},
                        {"time": rs["time"], "value": _r(rs["price"], current_price)},
                    ],
                })
                shapes.append({
                    "name": "Neckline",
                    "color": "#ef4444",
                    "style": "dashed",
                    "width": 2,
                    "points": [
                        {"time": t1["time"], "value": _r(t1["price"], current_price)},
                        {"time": recent[-1]["time"], "value": _r(t2["price"], current_price)},
                    ],
                })

    # 4B. Inverse Head & Shoulders (Bullish)
    if pattern_info is None and len(lows) >= 3 and len(highs) >= 2:
        ls, hd, rs = lows[-3], lows[-2], lows[-1]
        p1_list = [h for h in highs if ls["idx"] < h["idx"] < hd["idx"]]
        p2_list = [h for h in highs if hd["idx"] < h["idx"] < rs["idx"]]
        if p1_list and p2_list:
            p1 = max(p1_list, key=lambda x: x["price"])
            p2 = max(p2_list, key=lambda x: x["price"])
            shoulder_diff = abs(ls["price"] - rs["price"]) / max(hd["price"], 1e-6)
            if hd["price"] < ls["price"] * 0.998 and hd["price"] < rs["price"] * 0.998 and shoulder_diff <= 0.025:
                pattern_info = {
                    "name": "Inverse Head & Shoulders (Bullish Reversal)",
                    "direction": "BULLISH",
                    "confidence": 82,
                    "neckline": _r((p1["price"] + p2["price"]) / 2.0, current_price),
                    "summary": (
                        f"Inverse H&S bottom with Head at {_fmt(hd['price'], current_price)} and higher Right Shoulder ({_fmt(rs['price'], current_price)}). "
                        f"Break above Neckline ({_fmt((p1['price']+p2['price'])/2, current_price)}) confirms bullish expansion."
                    ),
                }
                shapes.append({
                    "name": "Inv H&S Contour",
                    "color": "#10b981",
                    "style": "solid",
                    "width": 2,
                    "points": [
                        {"time": ls["time"], "value": _r(ls["price"], current_price)},
                        {"time": p1["time"], "value": _r(p1["price"], current_price)},
                        {"time": hd["time"], "value": _r(hd["price"], current_price)},
                        {"time": p2["time"], "value": _r(p2["price"], current_price)},
                        {"time": rs["time"], "value": _r(rs["price"], current_price)},
                    ],
                })
                shapes.append({
                    "name": "Neckline",
                    "color": "#22d3ee",
                    "style": "dashed",
                    "width": 2,
                    "points": [
                        {"time": p1["time"], "value": _r(p1["price"], current_price)},
                        {"time": recent[-1]["time"], "value": _r(p2["price"], current_price)},
                    ],
                })

    # 4C. Double Top / Double Bottom
    if pattern_info is None and len(highs) >= 2 and len(lows) >= 1:
        h1, h2 = highs[-2], highs[-1]
        mid_lows = [l for l in lows if h1["idx"] < l["idx"] < h2["idx"]]
        if mid_lows and abs(h1["price"] - h2["price"]) / h1["price"] <= 0.0085:
            neck = min(mid_lows, key=lambda x: x["price"])
            pattern_info = {
                "name": "Double Top — M-Pattern (Bearish)",
                "direction": "BEARISH",
                "confidence": 78,
                "neckline": _r(neck["price"], current_price),
                "summary": (
                    f"Double rejection near {_fmt(h1['price'], current_price)} and {_fmt(h2['price'], current_price)} "
                    f"with support neckline at {_fmt(neck['price'], current_price)}."
                ),
            }
            shapes.append({
                "name": "Double Top",
                "color": "#ef4444",
                "style": "solid",
                "width": 2,
                "points": [
                    {"time": h1["time"], "value": _r(h1["price"], current_price)},
                    {"time": neck["time"], "value": _r(neck["price"], current_price)},
                    {"time": h2["time"], "value": _r(h2["price"], current_price)},
                ],
            })
            shapes.append({
                "name": "Neckline",
                "color": "#f59e0b",
                "style": "dashed",
                "width": 2,
                "points": [
                    {"time": neck["time"], "value": _r(neck["price"], current_price)},
                    {"time": recent[-1]["time"], "value": _r(neck["price"], current_price)},
                ],
            })

    if pattern_info is None and len(lows) >= 2 and len(highs) >= 1:
        l1, l2 = lows[-2], lows[-1]
        mid_highs = [h for h in highs if l1["idx"] < h["idx"] < l2["idx"]]
        if mid_highs and abs(l1["price"] - l2["price"]) / max(l1["price"], 1e-6) <= 0.0085:
            neck = max(mid_highs, key=lambda x: x["price"])
            pattern_info = {
                "name": "Double Bottom — W-Pattern (Bullish)",
                "direction": "BULLISH",
                "confidence": 78,
                "neckline": _r(neck["price"], current_price),
                "summary": (
                    f"Strong buyer defense twice near {_fmt(l1['price'], current_price)} and {_fmt(l2['price'], current_price)} "
                    f"targeting neckline break above {_fmt(neck['price'], current_price)}."
                ),
            }
            shapes.append({
                "name": "Double Bottom",
                "color": "#10b981",
                "style": "solid",
                "width": 2,
                "points": [
                    {"time": l1["time"], "value": _r(l1["price"], current_price)},
                    {"time": neck["time"], "value": _r(neck["price"], current_price)},
                    {"time": l2["time"], "value": _r(l2["price"], current_price)},
                ],
            })
            shapes.append({
                "name": "Neckline",
                "color": "#22d3ee",
                "style": "dashed",
                "width": 2,
                "points": [
                    {"time": neck["time"], "value": _r(neck["price"], current_price)},
                    {"time": recent[-1]["time"], "value": _r(neck["price"], current_price)},
                ],
            })

    # 4C-ext. Extended 22+ Chart & Harmonic Patterns (Triple Top/Bottom, Harmonics Bat/Gartley/Butterfly/Crab,
    #         Bullish/Bearish Flags & Pennants, Ascending/Descending Triangles, Rectangles, Cup & Handle)
    if pattern_info is None:
        ext = detect_extended_chart_and_harmonic_patterns(recent, highs, lows, current_price, bias)
        if ext:
            pattern_info = ext["pattern"]
            shapes.extend(ext["shapes"])

    # 4D. Trendline Channel / Triangle / Wedge (always draws clean structural trendlines!)
    if pattern_info is None and len(highs) >= 2 and len(lows) >= 2:
        h1, h2 = highs[-2], highs[-1]
        l1, l2 = lows[-2], lows[-1]
        h_slope = (h2["price"] - h1["price"]) / max(1, (h2["idx"] - h1["idx"]))
        l_slope = (l2["price"] - l1["price"]) / max(1, (l2["idx"] - l1["idx"]))

        # Extrapolate both trendlines cleanly to the last visible candle
        last_idx = len(recent) - 1
        last_t = recent[-1]["time"]
        h_end = h2["price"] + h_slope * (last_idx - h2["idx"])
        l_end = l2["price"] + l_slope * (last_idx - l2["idx"])

        # Clamp extrapolated endpoints so chart scale stays crisp
        max_p = max(c["high"] for c in recent) * 1.03
        min_p = min(c["low"] for c in recent) * 0.97
        h_end = max(min_p, min(max_p, h_end))
        l_end = max(min_p, min(max_p, l_end))

        if h_slope < 0 and l_slope < 0:
            if abs(h_slope) > abs(l_slope) * 1.25:
                p_name = "Falling Wedge (Watch for Bullish Break / Sell Resistance Until Break)"
                p_dir = "BEARISH" if bias == "BEARISH" else "BULLISH"
            else:
                p_name = "Descending Bearish Channel (Lower Highs & Lower Lows)"
                p_dir = "BEARISH"
            p_sum = (
                f"Resistance trendline slopes down from {_fmt(h1['price'], current_price)} to {_fmt(h2['price'], current_price)} "
                f"while lows descend ({_fmt(l1['price'], current_price)} → {_fmt(l2['price'], current_price)}), confirming seller dominance."
            )
        elif h_slope > 0 and l_slope > 0:
            if l_slope > h_slope * 1.25:
                p_name = "Rising Wedge (Watch for Bearish Breakdown)"
                p_dir = "BEARISH" if bias == "BEARISH" else "BULLISH"
            else:
                p_name = "Ascending Bullish Channel (Higher Highs & Higher Lows)"
                p_dir = "BULLISH"
            p_sum = (
                f"Rising support trendline from {_fmt(l1['price'], current_price)} to {_fmt(l2['price'], current_price)} "
                f"with ascending highs ({_fmt(h1['price'], current_price)} → {_fmt(h2['price'], current_price)}), confirming buyer control."
            )
        elif h_slope < 0 and l_slope >= 0:
            p_name = "Symmetrical / Descending Squeeze Triangle"
            p_dir = bias
            p_sum = (
                f"Price is coiling between descending resistance ({_fmt(h1['price'], current_price)} → {_fmt(h2['price'], current_price)}) "
                f"and rising support ({_fmt(l1['price'], current_price)} → {_fmt(l2['price'], current_price)}) — breakout expansion ahead."
            )
        else:
            p_name = "Broadening Consolidation Range"
            p_dir = bias
            p_sum = f"Price oscillating between swing ceiling {_fmt(h2['price'], current_price)} and swing floor {_fmt(l2['price'], current_price)}."

        pattern_info = {
            "name": p_name,
            "direction": p_dir,
            "confidence": 74,
            "neckline": None,
            "summary": p_sum,
        }
        shapes.append({
            "name": "Resistance Trendline",
            "color": "#ef4444",
            "style": "solid",
            "width": 2,
            "points": [
                {"time": h1["time"], "value": _r(h1["price"], current_price)},
                {"time": h2["time"], "value": _r(h2["price"], current_price)},
                {"time": last_t, "value": _r(h_end, current_price)},
            ] if h2["time"] < last_t else [
                {"time": h1["time"], "value": _r(h1["price"], current_price)},
                {"time": h2["time"], "value": _r(h2["price"], current_price)},
            ],
        })
        shapes.append({
            "name": "Support Trendline",
            "color": "#10b981",
            "style": "solid",
            "width": 2,
            "points": [
                {"time": l1["time"], "value": _r(l1["price"], current_price)},
                {"time": l2["time"], "value": _r(l2["price"], current_price)},
                {"time": last_t, "value": _r(l_end, current_price)},
            ] if l2["time"] < last_t else [
                {"time": l1["time"], "value": _r(l1["price"], current_price)},
                {"time": l2["time"], "value": _r(l2["price"], current_price)},
            ],
        })

    if pattern_info is None:
        pattern_info = {
            "name": "Range Structure",
            "direction": bias,
            "confidence": 60,
            "neckline": None,
            "summary": "Market consolidating tightly; await confirmed CHoCH/BOS expansion.",
        }

    # 5. Projected Scenario Path (clean 3-point arrow extending into future timestamps)
    projected_path: List[Dict[str, Any]] = []
    if len(recent) >= 3 and primary_plan:
        step_sec = max(60, recent[-1]["time"] - recent[-2]["time"])
        t0 = recent[-1]["time"]
        t1 = t0 + step_sec * 5
        t2 = t0 + step_sec * 13
        entry_mid = primary_plan.get("entry_mid", current_price)
        tp_target = primary_plan.get("tp2") or primary_plan.get("tp1") or current_price
        projected_path = [
            {"time": t0, "value": _r(current_price, current_price)},
            {"time": t1, "value": _r(entry_mid, current_price)},
            {"time": t2, "value": _r(tp_target, current_price)},
        ]

        # Add clean projected turn marker on latest candle showing why bias points Bullish/Bearish
        markers.append({
            "time": t0,
            "position": "aboveBar" if primary_plan.get("side") == "SELL" else "belowBar",
            "color": "#f5b942",
            "shape": "arrowDown" if primary_plan.get("side") == "SELL" else "arrowUp",
            "text": f"WATCH {primary_plan.get('side')} @ {_fmt(entry_mid, current_price)}",
        })

    # LightweightCharts requires markers sorted ascending by time and deduplicated nicely
    markers.sort(key=lambda m: m["time"])
    # Keep at most 1 marker per timestamp (prefer BOS/CHoCH/WATCH over HH/LH)
    priority = {"WATCH": 4, "CHoCH": 3, "BOS": 2, "SWEEP": 2, "HH": 1, "LH": 1, "HL": 1, "LL": 1}
    dedup: Dict[int, Dict[str, Any]] = {}
    for m in markers:
        t = m["time"]
        p_cur = max((v for k, v in priority.items() if m["text"].startswith(k)), default=0)
        if t not in dedup:
            dedup[t] = m
        else:
            p_old = max((v for k, v in priority.items() if dedup[t]["text"].startswith(k)), default=0)
            if p_cur >= p_old:
                dedup[t] = m

    final_markers = [dedup[k] for k in sorted(dedup.keys())][-14:]

    return {
        "pattern": pattern_info,
        "markers": final_markers,
        "shapes": shapes,
        "projected_path": projected_path,
        "structure_events": structure_events[-6:],
    }


def build_market_outlook_report(
    symbol: str,
    is_gold: bool,
    mode: str,
    timeframe: str,
    current_price: float,
    spot_gold_price: Optional[float],
    bias: str,
    sr: Dict[str, Any],
    pattern_data: Dict[str, Any],
    macro: Dict[str, Any],
    news: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Generates a clean, institutional template-style Market Outlook Report
    matching the user's preferred format (Market Outlook, Bearish Scenario,
    Bullish Scenario, Key Market Zones, Preferred Approach, and Post-TP Next-Move Plan).
    """
    is_intraday = (mode == "intraday")
    ref_p = spot_gold_price if (is_gold and spot_gold_price and not is_intraday) else current_price
    offset = (ref_p - current_price) if (is_gold and spot_gold_price and not is_intraday) else 0.0

    def adj(val: float) -> float:
        return _r(val + offset, ref_p)

    res = sr["resistances"]
    sup = sr["supports"]

    r1_lo, r1_hi = adj(res[0]["zone_low"]), adj(res[0]["zone_high"])
    r2_p, r3_p = adj(res[1]["price"]), adj(res[2]["price"])
    s1_lo, s1_hi = adj(sup[0]["zone_low"]), adj(sup[0]["zone_high"])
    s2_p, s3_p = adj(sup[1]["price"]), adj(sup[2]["price"])
    s3_lo, s3_hi = adj(sup[2]["zone_low"]), adj(sup[2]["zone_high"])
    r3_lo, r3_hi = adj(res[2]["zone_low"]), adj(res[2]["zone_high"])

    # Compute clean Bearish & Bullish 3-step target ladders
    sell_mid = (r1_lo + r1_hi) / 2.0
    b_tp1 = _r(max(s1_hi, sell_mid - (sell_mid - s1_lo) * 0.45), ref_p)
    b_tp2 = _r(s1_lo, ref_p)
    b_tp3 = _r(s2_p, ref_p)
    b_deep_lo, b_deep_hi = _r(min(s3_lo, s3_p), ref_p), _r(max(s3_hi, s3_p), ref_p)
    b_break_trigger = _r(s1_lo - abs(s1_hi - s1_lo) * 0.35, ref_p)

    buy_mid = (s1_lo + s1_hi) / 2.0
    u_tp1 = _r(min(r1_lo, buy_mid + (r1_hi - buy_mid) * 0.48), ref_p)
    u_tp2 = _r(r1_lo, ref_p)
    u_tp3 = _r(r1_hi, ref_p)
    if u_tp2 <= u_tp1:
        u_tp2 = _r((r1_lo + r1_hi) / 2.0, ref_p)
    if u_tp3 <= u_tp2:
        u_tp3 = _r(r2_p, ref_p)

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    # Find upcoming Monday (or current Monday) for Weekly header
    days_to_mon = (0 - now_utc.weekday()) % 7
    week_start = now_utc + datetime.timedelta(days=days_to_mon) if now_utc.weekday() >= 5 else now_utc - datetime.timedelta(days=now_utc.weekday())
    date_label = (
        f"Intraday Session — {now_utc.strftime('%d %B %Y')}"
        if is_intraday
        else f"Week Commencing {week_start.strftime('%d %B %Y')}"
    )

    asset_title = "XAUUSD (GOLD)" if is_gold else symbol
    title = f"{'INTRADAY' if is_intraday else 'WEEKLY'} MARKET OUTLOOK — {asset_title}"
    confirm_tf = "M5–M15" if is_intraday else "H1–H4"
    struct_tf = "M15/H1" if is_intraday else "H4/Daily"

    pat = pattern_data.get("pattern", {})
    pat_name = pat.get("name", "Consolidation Structure")

    # Forex Factory high-impact calendar note
    ff_events = news.get("forexfactory_calendar") or []
    usd_red = [e for e in ff_events if e.get("country") == "USD" and e.get("impact") == "High"]
    ff_note = ""
    if usd_red:
        top_ev = ", ".join(e["title"] for e in usd_red[:2])
        ff_note = f" Watch Forex Factory high-impact USD catalysts ({top_ev}) which can trigger sharp volatility sweeps."
    elif is_gold:
        dxy_p = (macro.get("dxy") or {}).get("price")
        if dxy_p:
            ff_note = f" Macro pressure from a firm US Dollar (DXY {dxy_p}) keeps upside bounces capped."

    pat_dir = pat.get("direction", bias)
    if bias == "BEARISH":
        pat_clause = (
            f"shows a short-term {pat_name} bounce attempt, though higher-timeframe sellers remain in control with lower highs"
            if pat_dir == "BULLISH"
            else f"currently prints a {pat_name}, showing that sellers remain in control with lower highs"
        )
        narrative = (
            f"AUREUS observes that {asset_title} is trading near {_fmt(ref_p, ref_p)} after facing rejection from the "
            f"{_fmt(r3_lo, ref_p)}–{_fmt(r3_hi, ref_p)} supply zone. The {struct_tf} chart {pat_clause} pressuring price toward key support.{ff_note}"
        )
        preferred = (
            f"Preferred approach is to favour SELL setups on confirmed retracements into {_fmt(r1_lo, ref_p)}–{_fmt(r1_hi, ref_p)} "
            f"while price remains below {_fmt(r1_hi, ref_p)}. However, the {_fmt(s1_lo, ref_p)}–{_fmt(s1_hi, ref_p)} support zone is critical—"
            f"if buyers sweep liquidity and print a bullish CHoCH/BOS, a corrective recovery may develop. Avoid chasing price and wait for confirmation."
        )
    elif bias == "BULLISH":
        narrative = (
            f"AUREUS observes that {asset_title} is trading near {_fmt(ref_p, ref_p)} with buyers defending structure above "
            f"{_fmt(s1_lo, ref_p)}–{_fmt(s1_hi, ref_p)}. The {struct_tf} chart shows {pat_name}, signaling bullish momentum "
            f"toward overhead resistance zones.{ff_note}"
        )
        preferred = (
            f"Preferred approach is to favour BUY setups on confirmed pullbacks into {_fmt(s1_lo, ref_p)}–{_fmt(s1_hi, ref_p)} "
            f"while price holds above {_fmt(s1_lo, ref_p)}. Watch for supply reaction near {_fmt(r1_lo, ref_p)}–{_fmt(r1_hi, ref_p)}. "
            f"Avoid chasing green candles—wait for liquidity sweeps and {confirm_tf} CHoCH/BOS confirmation."
        )
    else:
        narrative = (
            f"AUREUS observes that {asset_title} is consolidating near {_fmt(ref_p, ref_p)} inside a {pat_name} on {struct_tf}. "
            f"Price is trapped between immediate resistance ({_fmt(r1_lo, ref_p)}–{_fmt(r1_hi, ref_p)}) and support "
            f"({_fmt(s1_lo, ref_p)}–{_fmt(s1_hi, ref_p)}), awaiting a decisive liquidity sweep or CHoCH/BOS.{ff_note}"
        )
        preferred = (
            f"Preferred approach is patience at range extremes: look for SELL rejections at {_fmt(r1_lo, ref_p)}–{_fmt(r1_hi, ref_p)} "
            f"or BUY sweeps at {_fmt(s1_lo, ref_p)}–{_fmt(s1_hi, ref_p)} only after confirmed {confirm_tf} CHoCH/BOS."
        )

    bearish_scenario = (
        f"If price retraces towards {_fmt(r1_lo, ref_p)}–{_fmt(r1_hi, ref_p)} and confirms bearish CHoCH/BOS on {confirm_tf}, "
        f"favour SELL opportunities targeting {_fmt(b_tp1, ref_p)} → {_fmt(b_tp2, ref_p)} → {_fmt(b_tp3, ref_p)}. "
        f"A decisive close below {_fmt(b_break_trigger, ref_p)} exposes the deeper demand zone at {_fmt(b_deep_lo, ref_p)}–{_fmt(b_deep_hi, ref_p)}."
    )

    bullish_scenario = (
        f"If price tests the {_fmt(s1_lo, ref_p)}–{_fmt(s1_hi, ref_p)} support zone, sweeps liquidity and forms a strong bullish CHoCH/BOS on {confirm_tf}, "
        f"a recovery towards {_fmt(u_tp1, ref_p)} → {_fmt(u_tp2, ref_p)} → {_fmt(u_tp3, ref_p)} may develop. "
        f"However, this remains a corrective recovery unless buyers reclaim {_fmt(r2_p, ref_p)} on a strong close."
    )

    key_zones = [
        {
            "range": f"{_fmt(r1_lo, ref_p)}–{_fmt(r1_hi, ref_p)}",
            "role": "Immediate resistance and potential SELL area",
            "tone": "red",
        },
        {
            "range": f"{_fmt(s1_lo, ref_p)}–{_fmt(s1_hi, ref_p)}",
            "role": f"Main {'M15/H1' if is_intraday else 'H4'} support & liquidity sweep zone",
            "tone": "green",
        },
        {
            "range": f"{_fmt(b_deep_lo, ref_p)}–{_fmt(b_deep_hi, ref_p)}",
            "role": "Major demand zone and deeper downside objective",
            "tone": "green",
        },
        {
            "range": f"{_fmt(r3_lo, ref_p)}–{_fmt(r3_hi, ref_p)}",
            "role": "Strong supply zone and major overhead resistance",
            "tone": "red",
        },
    ]

    # Post-TP Lifecycle (What happens after all TPs hit?)
    post_tp_plan = {
        "tp1_action": f"Book 40–50% partial profit at TP1 ({_fmt(b_tp1 if bias != 'BULLISH' else u_tp1, ref_p)}) and move SL to Breakeven (risk-free trade).",
        "tp2_action": f"Secure 75–80% profit at TP2 ({_fmt(b_tp2 if bias != 'BULLISH' else u_tp2, ref_p)}) and trail SL behind the latest LH/HL swing or EMA 21.",
        "tp3_complete": (
            f"All TPs Hit (Cycle Complete at {_fmt(b_tp3 if bias != 'BULLISH' else u_tp3, ref_p)}): "
            f"Close remaining runner and enter Cooldown. The live chart NEVER stops, but avoid blindly re-entering at TP3 because price is now at a major Supply/Demand extreme."
        ),
        "next_wave_continuation": (
            f"Continuation Wave: If price prints a confirmed BOS close beyond {_fmt(b_tp3 if bias != 'BULLISH' else u_tp3, ref_p)} and retests it as flipped S/R, "
            f"the next macro objective opens toward {_fmt(b_deep_lo if bias != 'BULLISH' else r3_hi, ref_p)}."
        ),
        "next_wave_reversal": (
            f"Reversal Wave: If price sweeps liquidity at {_fmt(b_tp3 if bias != 'BULLISH' else u_tp3, ref_p)} and prints an opposing {confirm_tf} CHoCH, "
            f"the system flips to the opposite recovery scenario automatically."
        ),
    }

    plain_text = (
        f"{title}\n"
        f"{date_label}\n\n"
        f"Market Outlook\n"
        f"{narrative}\n\n"
        f"🎯 Trading Scenarios\n"
        f"🔻 BEARISH SCENARIO: {bearish_scenario}\n\n"
        f"🟢 BULLISH SCENARIO: {bullish_scenario}\n\n"
        f"🟠 KEY MARKET ZONES:\n"
        + "\n".join(f"- {z['range']}: {z['role']}." for z in key_zones)
        + f"\n\n{preferred}\n\n"
        f"🔄 After All TPs Hit:\n"
        f"- {post_tp_plan['tp3_complete']}\n"
        f"- {post_tp_plan['next_wave_continuation']}\n"
        f"- {post_tp_plan['next_wave_reversal']}\n\n"
        f"This is market analysis for informational purposes only and is not a recommendation or solicitation to invest."
    )

    return {
        "title": title,
        "date_label": date_label,
        "reference_price": _r(ref_p, ref_p),
        "reference_note": "Spot XAU/USD aligned" if (is_gold and spot_gold_price and not is_intraday) else f"{timeframe.upper()} chart price aligned",
        "narrative": narrative,
        "bearish_scenario": bearish_scenario,
        "bullish_scenario": bullish_scenario,
        "key_zones": key_zones,
        "preferred_approach": preferred,
        "post_tp_plan": post_tp_plan,
        "plain_text": plain_text,
    }
