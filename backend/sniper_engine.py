"""
AUREUS A+ Sniper Confluence Engine:
1. Full 30+ Candlestick Pattern Detector (Single, Double, Triple & Confirmation candles)
2. Full 22+ Chart & Harmonic Pattern Detector:
   - Reversal: Head & Shoulders, Inverted H&S, Double Top/Bottom, Triple Top/Bottom,
     Rising/Falling Wedge, Bullish/Bearish Cup & Handle, Bearish Diamond, Bearish Scallop, Bearish Island
   - Continuation/Bilateral: Bullish/Bearish Flag, Bullish/Bearish Pennant,
     Ascending/Descending/Symmetrical Triangle, Rectangle
   - Harmonics (Fibonacci XABCD): Gartley, Bat, Butterfly, Crab
3. Breakout & Retest + Trendline Continuation/Break & Retest + S/R Flip Detector
4. Multi-Timeframe Demand & Supply Zones (Order Blocks) + Fair Value Gaps (FVG / Imbalance)
5. Strict 6-Point A+ Sniper Confluence Scorer (Quality Gate — waits hours rather than forcing weak trades)
"""

import math
from typing import Any, Dict, List, Optional, Tuple


def _dec(p: float) -> int:
    if p >= 100:
        return 2
    if p >= 1:
        return 4
    return 6


def _r(val: float, ref: float) -> float:
    return round(val, _dec(ref))


def _fmt(val: float, ref: float) -> str:
    return f"{val:,.{_dec(ref)}f}"


# ============================================================================
# 1. FULL 30+ CANDLESTICK PATTERN DETECTOR
# ============================================================================

def detect_candlestick_patterns(candles: List[Dict[str, Any]], lookback: int = 8) -> Dict[str, Any]:
    """
    Scans the most recent candles for all 30+ classic & SMC candlestick patterns:
    Single: Hammer, Inverted Hammer, Dragonfly Doji, Hanging Man, Shooting Star,
            Gravestone Doji, Doji, Spinning Top, Bullish/Bearish Marubozu
    Double: Bullish/Bearish Engulfing, Bullish/Bearish Harami, Piercing Pattern,
            Dark Cloud Line, Tweezer Bottom/Top, Bullish/Bearish Kicker
    Triple+: Morning Star, Morning Doji Star, Evening Star, Evening Doji Star,
             Three White Soldiers, Three Black Crows, Bullish/Bearish Abandoned Baby,
             Bullish/Bearish Three Line Strike, Three Inside Up/Down, Three Outside Up/Down
    """
    n = len(candles)
    if n < 6:
        return {"detected": [], "latest": None, "bias": "NEUTRAL", "markers": []}

    # Compute rolling average body size for context
    avg_body = sum(abs(c["close"] - c["open"]) for c in candles[-25:]) / min(n, 25)
    avg_range = sum(max(c["high"] - c["low"], 1e-9) for c in candles[-25:]) / min(n, 25)
    avg_body = max(avg_body, 1e-9)
    avg_range = max(avg_range, 1e-9)

    def info(c: Dict[str, Any]) -> Dict[str, Any]:
        o, h, l, cl = c["open"], c["high"], c["low"], c["close"]
        rng = max(h - l, 1e-9)
        body = abs(cl - o)
        upper = h - max(o, cl)
        lower = min(o, cl) - l
        return {
            "o": o, "h": h, "l": l, "c": cl, "t": c["time"],
            "rng": rng, "body": body, "upper": upper, "lower": lower,
            "bull": cl > o, "bear": cl < o,
            "body_ratio": body / rng,
            "is_doji": body <= rng * 0.12,
            "is_small": body <= rng * 0.30,
            "is_large": body >= avg_body * 1.15 and (body / rng) >= 0.55,
            "mid": (o + cl) / 2.0,
        }

    found: List[Dict[str, Any]] = []
    start_idx = max(4, n - lookback)

    for i in range(start_idx, n):
        c0 = info(candles[i])
        c1 = info(candles[i - 1])
        c2 = info(candles[i - 2])
        c3 = info(candles[i - 3])

        # Local prior 5-bar mini-trend
        prior_move = candles[i - 1]["close"] - candles[max(0, i - 6)]["close"]
        in_downtrend = prior_move < 0
        in_uptrend = prior_move > 0

        def add_pat(name: str, direction: str, strength: int, kind: str):
            found.append({
                "name": name,
                "direction": direction,  # BULLISH | BEARISH | NEUTRAL
                "strength": strength,    # 1..5
                "kind": kind,
                "time": c0["t"],
                "price": c0["c"],
                "bars_ago": (n - 1) - i,
            })

        # --- SINGLE CANDLE PATTERNS ---
        if c0["is_doji"]:
            if c0["lower"] >= c0["rng"] * 0.62 and c0["upper"] <= c0["rng"] * 0.15:
                add_pat("Dragonfly Doji", "BULLISH", 4, "single")
            elif c0["upper"] >= c0["rng"] * 0.62 and c0["lower"] <= c0["rng"] * 0.15:
                add_pat("Gravestone Doji", "BEARISH", 4, "single")
            else:
                add_pat("Doji (Indecision)", "NEUTRAL", 2, "single")
        elif c0["body_ratio"] >= 0.85 and c0["body"] >= avg_body * 1.25:
            if c0["bull"]:
                add_pat("Bullish Marubozu", "BULLISH", 5, "single")
            else:
                add_pat("Bearish Marubozu", "BEARISH", 5, "single")
        elif c0["is_small"]:
            if c0["lower"] >= c0["body"] * 2.1 and c0["upper"] <= c0["body"] * 0.6:
                if in_downtrend:
                    add_pat("Hammer (Bullish Pin Bar)", "BULLISH", 4, "single")
                else:
                    add_pat("Hanging Man", "BEARISH", 3, "single")
            elif c0["upper"] >= c0["body"] * 2.1 and c0["lower"] <= c0["body"] * 0.6:
                if in_uptrend:
                    add_pat("Shooting Star (Bearish Pin Bar)", "BEARISH", 4, "single")
                else:
                    add_pat("Inverted Hammer", "BULLISH", 3, "single")
            elif c0["upper"] >= c0["body"] * 0.9 and c0["lower"] >= c0["body"] * 0.9:
                add_pat("Spinning Top", "NEUTRAL", 2, "single")

        # --- DOUBLE CANDLE PATTERNS ---
        # Bullish / Bearish Engulfing
        if c1["bear"] and c0["bull"] and c0["c"] >= c1["o"] and c0["o"] <= c1["c"] and c0["body"] > c1["body"] * 1.05:
            add_pat("Bullish Engulfing", "BULLISH", 5, "double")
        if c1["bull"] and c0["bear"] and c0["c"] <= c1["o"] and c0["o"] >= c1["c"] and c0["body"] > c1["body"] * 1.05:
            add_pat("Bearish Engulfing", "BEARISH", 5, "double")

        # Bullish / Bearish Harami
        if c1["bear"] and c1["is_large"] and c0["bull"] and c0["o"] > c1["c"] and c0["c"] < c1["o"] and c0["body"] < c1["body"] * 0.65:
            add_pat("Bullish Harami", "BULLISH", 3, "double")
        if c1["bull"] and c1["is_large"] and c0["bear"] and c0["o"] < c1["c"] and c0["c"] > c1["o"] and c0["body"] < c1["body"] * 0.65:
            add_pat("Bearish Harami", "BEARISH", 3, "double")

        # Piercing Pattern / Dark Cloud Cover
        if in_downtrend and c1["bear"] and c1["is_large"] and c0["bull"] and c0["o"] <= c1["c"] * 1.001 and c0["c"] > c1["mid"] and c0["c"] < c1["o"]:
            add_pat("Piercing Pattern", "BULLISH", 4, "double")
        if in_uptrend and c1["bull"] and c1["is_large"] and c0["bear"] and c0["o"] >= c1["c"] * 0.999 and c0["c"] < c1["mid"] and c0["c"] > c1["o"]:
            add_pat("Dark Cloud Cover", "BEARISH", 4, "double")

        # Tweezer Bottom / Top
        tol = avg_range * 0.14
        if in_downtrend and c1["bear"] and c0["bull"] and abs(c1["l"] - c0["l"]) <= tol:
            add_pat("Tweezer Bottom", "BULLISH", 4, "double")
        if in_uptrend and c1["bull"] and c0["bear"] and abs(c1["h"] - c0["h"]) <= tol:
            add_pat("Tweezer Top", "BEARISH", 4, "double")

        # Bullish / Bearish Kicker
        if c1["bear"] and c1["is_large"] and c0["bull"] and c0["is_large"] and c0["o"] >= c1["o"] * 0.9995:
            add_pat("Bullish Kicker", "BULLISH", 5, "double")
        if c1["bull"] and c1["is_large"] and c0["bear"] and c0["is_large"] and c0["o"] <= c1["o"] * 1.0005:
            add_pat("Bearish Kicker", "BEARISH", 5, "double")

        # --- TRIPLE+ CANDLE & CONFIRMATION PATTERNS ---
        # Morning Star / Morning Doji Star / Bullish Abandoned Baby
        if c2["bear"] and c2["is_large"] and c1["is_small"] and c0["bull"] and c0["c"] > c2["mid"]:
            if c1["is_doji"] and c1["h"] < min(c2["l"], c0["l"]):
                add_pat("Bullish Abandoned Baby", "BULLISH", 5, "triple")
            elif c1["is_doji"]:
                add_pat("Morning Doji Star", "BULLISH", 5, "triple")
            else:
                add_pat("Morning Star", "BULLISH", 5, "triple")

        # Evening Star / Evening Doji Star / Bearish Abandoned Baby
        if c2["bull"] and c2["is_large"] and c1["is_small"] and c0["bear"] and c0["c"] < c2["mid"]:
            if c1["is_doji"] and c1["l"] > max(c2["h"], c0["h"]):
                add_pat("Bearish Abandoned Baby", "BEARISH", 5, "triple")
            elif c1["is_doji"]:
                add_pat("Evening Doji Star", "BEARISH", 5, "triple")
            else:
                add_pat("Evening Star", "BEARISH", 5, "triple")

        # Three White Soldiers / Three Black Crows
        if c2["bull"] and c1["bull"] and c0["bull"] and c0["c"] > c1["c"] > c2["c"] and c0["body"] > avg_body * 0.7 and c1["body"] > avg_body * 0.7:
            add_pat("Three White Soldiers", "BULLISH", 5, "triple")
        if c2["bear"] and c1["bear"] and c0["bear"] and c0["c"] < c1["c"] < c2["c"] and c0["body"] > avg_body * 0.7 and c1["body"] > avg_body * 0.7:
            add_pat("Three Black Crows", "BEARISH", 5, "triple")

        # Three Line Strike (4-candle)
        if c3["bear"] and c2["bear"] and c1["bear"] and c1["c"] < c2["c"] < c3["c"] and c0["bull"] and c0["c"] > c3["o"]:
            add_pat("Bullish Three Line Strike", "BULLISH", 5, "quad")
        if c3["bull"] and c2["bull"] and c1["bull"] and c1["c"] > c2["c"] > c3["c"] and c0["bear"] and c0["c"] < c3["o"]:
            add_pat("Bearish Three Line Strike", "BEARISH", 5, "quad")

        # Three Inside Up / Down (Harami + Confirmation)
        if c2["bear"] and c2["is_large"] and c1["bull"] and c1["o"] > c2["c"] and c1["c"] < c2["o"] and c0["bull"] and c0["c"] > c2["o"]:
            add_pat("Three Inside Up", "BULLISH", 5, "triple")
        if c2["bull"] and c2["is_large"] and c1["bear"] and c1["o"] < c2["c"] and c1["c"] > c2["o"] and c0["bear"] and c0["c"] < c2["o"]:
            add_pat("Three Inside Down", "BEARISH", 5, "triple")

        # Three Outside Up / Down (Engulfing + Confirmation)
        if c2["bear"] and c1["bull"] and c1["c"] > c2["o"] and c1["o"] < c2["c"] and c0["bull"] and c0["c"] > c1["c"]:
            add_pat("Three Outside Up", "BULLISH", 5, "triple")
        if c2["bull"] and c1["bear"] and c1["c"] < c2["o"] and c1["o"] > c2["c"] and c0["bear"] and c0["c"] < c1["c"]:
            add_pat("Three Outside Down", "BEARISH", 5, "triple")

    # Sort newest & strongest first
    found.sort(key=lambda x: (x["bars_ago"], -x["strength"]))
    # Deduplicate by name
    seen = set()
    unique: List[Dict[str, Any]] = []
    for p in found:
        if p["name"] not in seen:
            seen.add(p["name"])
            unique.append(p)

    # Strongest directional confirmation within last 4 bars
    recent_dir = [p for p in unique if p["bars_ago"] <= 4 and p["direction"] != "NEUTRAL"]
    latest = recent_dir[0] if recent_dir else (unique[0] if unique else None)
    bull_pts = sum(p["strength"] for p in recent_dir if p["direction"] == "BULLISH")
    bear_pts = sum(p["strength"] for p in recent_dir if p["direction"] == "BEARISH")
    bias = "BULLISH" if bull_pts > bear_pts else ("BEARISH" if bear_pts > bull_pts else "NEUTRAL")

    # Build clean chart markers for top 2 candlestick confirmations
    markers = []
    for p in recent_dir[:2]:
        markers.append({
            "time": p["time"],
            "position": "belowBar" if p["direction"] == "BULLISH" else "aboveBar",
            "color": "#22c55e" if p["direction"] == "BULLISH" else "#f43f5e",
            "shape": "arrowUp" if p["direction"] == "BULLISH" else "arrowDown",
            "text": p["name"].split(" (")[0][:18],
        })

    return {
        "detected": unique[:6],
        "latest": latest,
        "bias": bias,
        "has_confirmation": bool(recent_dir),
        "is_indecision_only": (not recent_dir) and bool(unique),
        "markers": markers,
    }


# ============================================================================
# 2. MULTI-TIMEFRAME DEMAND / SUPPLY ZONES (ORDER BLOCKS) & FAIR VALUE GAPS
# ============================================================================

def detect_supply_demand_and_fvg(candles: List[Dict[str, Any]], tf_label: str) -> Dict[str, Any]:
    """
    Detects fresh SMC Demand Zones (Bullish Order Blocks), Supply Zones (Bearish Order Blocks),
    and Fair Value Gaps (FVG / Imbalances) for a given timeframe.
    """
    recent = candles[-120:] if len(candles) > 120 else candles
    if len(recent) < 15:
        return {"tf": tf_label, "demand": None, "supply": None, "fvgs": [], "price_in_zone": "NONE"}

    cur = recent[-1]["close"]
    avg_rng = sum(max(c["high"] - c["low"], 1e-9) for c in recent[-30:]) / min(len(recent), 30)

    demand_zones = []
    supply_zones = []
    fvgs = []

    for i in range(2, len(recent) - 1):
        prev_c = recent[i - 1]
        cur_c = recent[i]
        next_c = recent[i + 1]

        # Bullish FVG: next_c.low > prev_c.high
        if next_c["low"] > prev_c["high"] and (next_c["low"] - prev_c["high"]) >= avg_rng * 0.25:
            fvgs.append({
                "type": "BULLISH_FVG",
                "low": _r(prev_c["high"], cur),
                "high": _r(next_c["low"], cur),
                "time": cur_c["time"],
            })
        # Bearish FVG: next_c.high < prev_c.low
        if next_c["high"] < prev_c["low"] and (prev_c["low"] - next_c["high"]) >= avg_rng * 0.25:
            fvgs.append({
                "type": "BEARISH_FVG",
                "low": _r(next_c["high"], cur),
                "high": _r(prev_c["low"], cur),
                "time": cur_c["time"],
            })

        # Demand Order Block: Bearish base candle followed by strong bullish displacement
        disp_up = (cur_c["close"] - cur_c["open"]) >= avg_rng * 1.15
        if prev_c["close"] < prev_c["open"] and disp_up and prev_c["low"] < cur * 1.002:
            # Check not cleanly invalidated below
            subsequent_low = min(c["low"] for c in recent[i + 1:])
            if subsequent_low >= prev_c["low"] * 0.9992:
                demand_zones.append({
                    "low": _r(prev_c["low"], cur),
                    "high": _r(max(prev_c["open"], prev_c["high"] - (prev_c["high"] - prev_c["low"]) * 0.2), cur),
                    "time": prev_c["time"],
                    "fresh": subsequent_low > prev_c["open"],
                })

        # Supply Order Block: Bullish base candle followed by strong bearish displacement
        disp_dn = (cur_c["open"] - cur_c["close"]) >= avg_rng * 1.15
        if prev_c["close"] > prev_c["open"] and disp_dn and prev_c["high"] > cur * 0.998:
            subsequent_high = max(c["high"] for c in recent[i + 1:])
            if subsequent_high <= prev_c["high"] * 1.0008:
                supply_zones.append({
                    "low": _r(min(prev_c["open"], prev_c["low"] + (prev_c["high"] - prev_c["low"]) * 0.2), cur),
                    "high": _r(prev_c["high"], cur),
                    "time": prev_c["time"],
                    "fresh": subsequent_high < prev_c["open"],
                })

    # Pick closest valid Demand below/near price and Supply above/near price
    nearest_demand = sorted(demand_zones, key=lambda z: abs(cur - z["high"]))[0] if demand_zones else None
    nearest_supply = sorted(supply_zones, key=lambda z: abs(z["low"] - cur))[0] if supply_zones else None

    # Fallback to swing extreme zones if no displacement OB found
    if not nearest_demand:
        min_c = min(recent[-40:], key=lambda c: c["low"])
        nearest_demand = {"low": _r(min_c["low"], cur), "high": _r(min_c["low"] + avg_rng * 0.6, cur), "fresh": True}
    if not nearest_supply:
        max_c = max(recent[-40:], key=lambda c: c["high"])
        nearest_supply = {"low": _r(max_c["high"] - avg_rng * 0.6, cur), "high": _r(max_c["high"], cur), "fresh": True}

    tol = avg_rng * 0.65
    in_demand = nearest_demand and (nearest_demand["low"] - tol <= cur <= nearest_demand["high"] + tol)
    in_supply = nearest_supply and (nearest_supply["low"] - tol <= cur <= nearest_supply["high"] + tol)
    zone_state = "IN_DEMAND" if in_demand else ("IN_SUPPLY" if in_supply else "MID_RANGE")

    return {
        "tf": tf_label,
        "demand": nearest_demand,
        "supply": nearest_supply,
        "fvgs": fvgs[-4:],
        "price_in_zone": zone_state,
    }


# ============================================================================
# 3. EXTENDED CHART + HARMONIC PATTERN DETECTOR (ALL 22+ PATTERNS)
# ============================================================================

def _calc_local_atr(candles: List[Dict[str, Any]], period: int = 14) -> float:
    if len(candles) < 3:
        return max(candles[-1]["high"] - candles[-1]["low"], 1e-6) if candles else 1.0
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["high"], candles[i]["low"], candles[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    sub = trs[-period:] if len(trs) >= period else trs
    return max(sum(sub) / max(len(sub), 1), 1e-6)


def _best_outer_trendline(
    recent: List[Dict[str, Any]],
    pivots: List[Dict[str, Any]],
    is_upper: bool,
    atr_val: float,
) -> Optional[Dict[str, Any]]:
    """
    Finds the cleanest outer trendline among the most recent swing pivots that does NOT
    get sliced through by intermediate candle closes (true chart-accurate trendline).
    """
    if len(pivots) < 2:
        return None
    cand_pivs = pivots[-5:]
    n = len(recent)
    best = None
    best_score = -1e9
    tol = atr_val * 0.35

    for a_i in range(len(cand_pivs) - 1):
        for b_i in range(a_i + 1, len(cand_pivs)):
            p1, p2 = cand_pivs[a_i], cand_pivs[b_i]
            dx = p2["idx"] - p1["idx"]
            if dx < 4:
                continue
            slope = (p2["price"] - p1["price"]) / dx
            violations = 0
            touches = 2
            for j in range(p1["idx"] + 1, min(n, p2["idx"] + 1)):
                line_y = p1["price"] + slope * (j - p1["idx"])
                c = recent[j]
                if is_upper:
                    if c["close"] > line_y + tol:
                        violations += 1
                    elif abs(c["high"] - line_y) <= tol * 0.7:
                        touches += 1
                else:
                    if c["close"] < line_y - tol:
                        violations += 1
                    elif abs(c["low"] - line_y) <= tol * 0.7:
                        touches += 1
            recency = p2["idx"] / max(n, 1)
            score = touches * 8.0 + recency * 12.0 - violations * 10.0 - (0.08 * dx)
            if score > best_score:
                best_score = score
                best = {"p1": p1, "p2": p2, "slope": slope, "touches": touches, "violations": violations}
    return best


def collect_extended_chart_and_harmonic_candidates(
    recent: List[Dict[str, Any]],
    highs: List[Dict[str, Any]],
    lows: List[Dict[str, Any]],
    current_price: float,
    bias: str,
) -> List[Dict[str, Any]]:
    """
    Evaluates ALL extended reversal, continuation (Flags/Pennants/Triangles/Rectangles),
    and Fibonacci XABCD Harmonic patterns with strict prior-trend, flagpole, and outer-trendline
    validation, returning scored candidates so the cleanest & most recent pattern wins.
    """
    n = len(recent)
    if n < 22:
        return []

    atr_val = _calc_local_atr(recent, 14)
    candidates: List[Dict[str, Any]] = []

    def add_cand(name: str, direction: str, confidence: int, neckline: Optional[float], summary: str, shapes: List[Dict[str, Any]], end_idx: int, priority_bonus: float = 0.0):
        recency = max(0.0, 20.0 - ((n - 1) - end_idx) * 0.85)
        candidates.append({
            "score": confidence + recency + priority_bonus,
            "end_idx": end_idx,
            "pattern": {
                "name": name,
                "direction": direction,
                "confidence": confidence,
                "neckline": _r(neckline, current_price) if neckline is not None else None,
                "summary": summary,
            },
            "shapes": shapes,
        })

    # --- A. TRIPLE TOP / TRIPLE BOTTOM (with strict prior-trend & height checks) ---
    if len(highs) >= 3 and len(lows) >= 2:
        h1, h2, h3 = highs[-3], highs[-2], highs[-1]
        top_avg = (h1["price"] + h2["price"] + h3["price"]) / 3.0
        mid_lows = [l for l in lows if h1["idx"] < l["idx"] < h3["idx"]]
        if mid_lows:
            neck = min(mid_lows, key=lambda x: x["price"])
            pat_h = top_avg - neck["price"]
            prior_lo = min(c["low"] for c in recent[max(0, h1["idx"] - 25):h1["idx"] + 1])
            prior_up = (h1["price"] - prior_lo) >= max(atr_val * 1.4, top_avg * 0.0028)
            tight_tops = max(abs(h1["price"] - top_avg), abs(h2["price"] - top_avg), abs(h3["price"] - top_avg)) <= min(top_avg * 0.0045, max(atr_val * 0.9, pat_h * 0.28))
            not_broken_up = max(c["close"] for c in recent[h3["idx"]:]) <= max(h1["price"], h2["price"], h3["price"]) + atr_val * 0.5
            if prior_up and pat_h >= max(atr_val * 1.3, top_avg * 0.0025) and tight_tops and not_broken_up and (n - 1 - h3["idx"]) <= 20:
                add_cand(
                    "Triple Top (Bearish Reversal)", "BEARISH", 86, neck["price"],
                    f"After rallying from {_fmt(prior_lo, current_price)}, price rejected 3 times near {_fmt(top_avg, current_price)} — breakdown neckline at {_fmt(neck['price'], current_price)}.",
                    [
                        {"name": "Triple Top Resistance", "color": "#ef4444", "style": "solid", "width": 2,
                         "points": [{"time": h1["time"], "value": _r(top_avg, current_price)}, {"time": recent[-1]["time"], "value": _r(top_avg, current_price)}]},
                        {"name": "Neckline", "color": "#f59e0b", "style": "dashed", "width": 2,
                         "points": [{"time": neck["time"], "value": _r(neck["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(neck["price"], current_price)}]},
                    ],
                    h3["idx"], priority_bonus=5.0,
                )

    if len(lows) >= 3 and len(highs) >= 2:
        l1, l2, l3 = lows[-3], lows[-2], lows[-1]
        bot_avg = (l1["price"] + l2["price"] + l3["price"]) / 3.0
        mid_highs = [h for h in highs if l1["idx"] < h["idx"] < l3["idx"]]
        if mid_highs:
            neck = max(mid_highs, key=lambda x: x["price"])
            pat_h = neck["price"] - bot_avg
            prior_hi = max(c["high"] for c in recent[max(0, l1["idx"] - 25):l1["idx"] + 1])
            prior_dn = (prior_hi - l1["price"]) >= max(atr_val * 1.4, bot_avg * 0.0028)
            tight_bots = max(abs(l1["price"] - bot_avg), abs(l2["price"] - bot_avg), abs(l3["price"] - bot_avg)) <= min(bot_avg * 0.0045, max(atr_val * 0.9, pat_h * 0.28))
            not_broken_dn = min(c["close"] for c in recent[l3["idx"]:]) >= min(l1["price"], l2["price"], l3["price"]) - atr_val * 0.5
            if prior_dn and pat_h >= max(atr_val * 1.3, bot_avg * 0.0025) and tight_bots and not_broken_dn and (n - 1 - l3["idx"]) <= 20:
                add_cand(
                    "Triple Bottom (Bullish Reversal)", "BULLISH", 86, neck["price"],
                    f"After trending down from {_fmt(prior_hi, current_price)}, buyers defended support 3 times near {_fmt(bot_avg, current_price)} — breakout neckline at {_fmt(neck['price'], current_price)}.",
                    [
                        {"name": "Triple Bottom Support", "color": "#10b981", "style": "solid", "width": 2,
                         "points": [{"time": l1["time"], "value": _r(bot_avg, current_price)}, {"time": recent[-1]["time"], "value": _r(bot_avg, current_price)}]},
                        {"name": "Neckline", "color": "#22d3ee", "style": "dashed", "width": 2,
                         "points": [{"time": neck["time"], "value": _r(neck["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(neck["price"], current_price)}]},
                    ],
                    l3["idx"], priority_bonus=5.0,
                )

    # --- B. HARMONIC XABCD PATTERNS (GARTLEY, BAT, BUTTERFLY, CRAB) ---
    pivots = sorted(
        [dict(p, kind="H") for p in highs] + [dict(p, kind="L") for p in lows],
        key=lambda x: x["idx"],
    )
    alt_pivots: List[Dict[str, Any]] = []
    for p in pivots:
        if not alt_pivots or alt_pivots[-1]["kind"] != p["kind"]:
            alt_pivots.append(p)
        else:
            if (p["kind"] == "H" and p["price"] > alt_pivots[-1]["price"]) or (p["kind"] == "L" and p["price"] < alt_pivots[-1]["price"]):
                alt_pivots[-1] = p

    if len(alt_pivots) >= 5:
        X, A, B, C, D = alt_pivots[-5:]
        xa = abs(A["price"] - X["price"])
        ab = abs(B["price"] - A["price"])
        bc = abs(C["price"] - B["price"])
        ad = abs(D["price"] - A["price"])
        if xa >= atr_val * 2.0 and ab >= atr_val * 0.8:
            ab_xa = ab / xa
            bc_ab = bc / ab
            ad_xa = ad / xa
            is_bull_harm = (X["kind"] == "L" and D["kind"] == "L")
            harm_dir = "BULLISH" if is_bull_harm else "BEARISH"
            harm_name = None
            if 0.38 <= ab_xa <= 0.52 and 0.38 <= bc_ab <= 0.89 and 0.82 <= ad_xa <= 0.94:
                harm_name = f"Harmonic Bat ({harm_dir})"
            elif 0.56 <= ab_xa <= 0.67 and 0.38 <= bc_ab <= 0.89 and 0.72 <= ad_xa <= 0.83:
                harm_name = f"Harmonic Gartley ({harm_dir})"
            elif 0.72 <= ab_xa <= 0.84 and 0.38 <= bc_ab <= 0.89 and 1.18 <= ad_xa <= 1.38:
                harm_name = f"Harmonic Butterfly ({harm_dir})"
            elif 0.38 <= ab_xa <= 0.66 and 0.38 <= bc_ab <= 0.89 and 1.50 <= ad_xa <= 1.72:
                harm_name = f"Harmonic Crab ({harm_dir})"

            if harm_name and (n - 1 - D["idx"]) <= 15:
                add_cand(
                    harm_name, harm_dir, 84, B["price"],
                    f"{harm_name} completed at Point D ({_fmt(D['price'], current_price)}) with Fibonacci AB/XA={ab_xa:.2f}, AD/XA={ad_xa:.2f}.",
                    [{"name": harm_name, "color": "#22d3ee" if is_bull_harm else "#f43f5e", "style": "solid", "width": 2,
                      "points": [{"time": pt["time"], "value": _r(pt["price"], current_price)} for pt in (X, A, B, C, D)]}],
                    D["idx"], priority_bonus=3.0,
                )

    # --- C. BULLISH / BEARISH FLAG & PENNANT (Exact Flagpole + Parallel/Converging Channel + <=55% Retrace) ---
    upper_tl = _best_outer_trendline(recent, highs, is_upper=True, atr_val=atr_val)
    lower_tl = _best_outer_trendline(recent, lows, is_upper=False, atr_val=atr_val)

    if upper_tl and lower_tl:
        h1, h2, h_slope = upper_tl["p1"], upper_tl["p2"], upper_tl["slope"]
        l1, l2, l_slope = lower_tl["p1"], lower_tl["p2"], lower_tl["slope"]
        consol_start = min(h1["idx"], l1["idx"])
        consol_end = max(h2["idx"], l2["idx"])
        consol_len = consol_end - consol_start
        last_idx = n - 1
        last_t = recent[-1]["time"]

        def _tl_points(p1: Dict[str, Any], p2: Dict[str, Any], slope: float) -> List[Dict[str, Any]]:
            y_end = p2["price"] + slope * (last_idx - p2["idx"])
            max_p = max(c["high"] for c in recent) * 1.02
            min_p = min(c["low"] for c in recent) * 0.98
            y_end = max(min_p, min(max_p, y_end))
            pts = [
                {"time": p1["time"], "value": _r(p1["price"], current_price)},
                {"time": p2["time"], "value": _r(p2["price"], current_price)},
            ]
            if p2["time"] < last_t:
                pts.append({"time": last_t, "value": _r(y_end, current_price)})
            return pts

        if consol_start >= 6 and 4 <= consol_len <= 34 and (last_idx - consol_end) <= 14:
            pole_slice = recent[max(0, consol_start - 16):consol_start + 1]
            pole_low_bar = min(pole_slice, key=lambda c: c["low"])
            pole_high_bar = max(pole_slice, key=lambda c: c["high"])
            pole_low_idx = recent.index(pole_low_bar)
            pole_high_idx = recent.index(pole_high_bar)
            consol_bars = recent[consol_start:]
            consol_low = min(c["low"] for c in consol_bars)
            consol_high = max(c["high"] for c in consol_bars)

            # 1) Bullish Flag: Pole UP (low before high, height >= 2.2 ATR) + tight parallel downward channel (retrace <= 55%)
            up_pole_h = pole_high_bar["high"] - pole_low_bar["low"]
            if pole_low_idx < pole_high_idx and up_pole_h >= max(atr_val * 2.2, current_price * 0.0038):
                retrace_ratio = (pole_high_bar["high"] - consol_low) / max(up_pole_h, 1e-6)
                if h_slope < 0 and l_slope < 0 and retrace_ratio <= 0.55:
                    slope_ratio = abs(h_slope) / max(abs(l_slope), 1e-9)
                    if 0.35 <= slope_ratio <= 2.8:
                        breakout_lvl = h2["price"] + h_slope * (last_idx - h2["idx"])
                        add_cand(
                            "Bullish Flag (Continuation)", "BULLISH", 85, breakout_lvl,
                            f"Strong upward flagpole ({_fmt(pole_low_bar['low'], current_price)} → {_fmt(pole_high_bar['high'], current_price)}) with shallow {retrace_ratio*100:.0f}% downward flag channel — breakout above {_fmt(breakout_lvl, current_price)} continues uptrend.",
                            [
                                {"name": "Bull Flagpole", "color": "#f5b942", "style": "dashed", "width": 2,
                                 "points": [{"time": pole_low_bar["time"], "value": _r(pole_low_bar["low"], current_price)}, {"time": pole_high_bar["time"], "value": _r(pole_high_bar["high"], current_price)}]},
                                {"name": "Flag Upper", "color": "#10b981", "style": "solid", "width": 2, "points": _tl_points(h1, h2, h_slope)},
                                {"name": "Flag Lower", "color": "#22d3ee", "style": "solid", "width": 2, "points": _tl_points(l1, l2, l_slope)},
                            ],
                            consol_end, priority_bonus=8.0,
                        )
                elif h_slope < 0 and l_slope > 0 and retrace_ratio <= 0.50:
                    breakout_lvl = h2["price"] + h_slope * (last_idx - h2["idx"])
                    add_cand(
                        "Bullish Pennant (Continuation)", "BULLISH", 83, breakout_lvl,
                        f"Sharp upward flagpole ({_fmt(pole_low_bar['low'], current_price)} → {_fmt(pole_high_bar['high'], current_price)}) coiling into a tight symmetrical pennant — watch breakout & retest above {_fmt(breakout_lvl, current_price)}.",
                        [
                            {"name": "Bull Pole", "color": "#f5b942", "style": "dashed", "width": 2,
                             "points": [{"time": pole_low_bar["time"], "value": _r(pole_low_bar["low"], current_price)}, {"time": pole_high_bar["time"], "value": _r(pole_high_bar["high"], current_price)}]},
                            {"name": "Pennant Upper", "color": "#ef4444", "style": "solid", "width": 2, "points": _tl_points(h1, h2, h_slope)},
                            {"name": "Pennant Lower", "color": "#10b981", "style": "solid", "width": 2, "points": _tl_points(l1, l2, l_slope)},
                        ],
                        consol_end, priority_bonus=3.0,
                    )

            # 2) Bearish Flag: Pole DOWN (high before low, height >= 2.2 ATR) + tight parallel upward channel (retrace <= 55%)
            dn_pole_h = pole_high_bar["high"] - pole_low_bar["low"]
            if pole_high_idx < pole_low_idx and dn_pole_h >= max(atr_val * 2.2, current_price * 0.0038):
                retrace_ratio = (consol_high - pole_low_bar["low"]) / max(dn_pole_h, 1e-6)
                if h_slope > 0 and l_slope > 0 and retrace_ratio <= 0.55:
                    slope_ratio = abs(h_slope) / max(abs(l_slope), 1e-9)
                    if 0.35 <= slope_ratio <= 2.8:
                        breakdown_lvl = l2["price"] + l_slope * (last_idx - l2["idx"])
                        add_cand(
                            "Bearish Flag (Continuation)", "BEARISH", 85, breakdown_lvl,
                            f"Sharp downward flagpole ({_fmt(pole_high_bar['high'], current_price)} → {_fmt(pole_low_bar['low'], current_price)}) with weak {retrace_ratio*100:.0f}% upward flag bounce — breakdown below {_fmt(breakdown_lvl, current_price)} resumes drop.",
                            [
                                {"name": "Bear Flagpole", "color": "#f5b942", "style": "dashed", "width": 2,
                                 "points": [{"time": pole_high_bar["time"], "value": _r(pole_high_bar["high"], current_price)}, {"time": pole_low_bar["time"], "value": _r(pole_low_bar["low"], current_price)}]},
                                {"name": "Flag Upper", "color": "#f59e0b", "style": "solid", "width": 2, "points": _tl_points(h1, h2, h_slope)},
                                {"name": "Flag Lower", "color": "#ef4444", "style": "solid", "width": 2, "points": _tl_points(l1, l2, l_slope)},
                            ],
                            consol_end, priority_bonus=8.0,
                        )
                elif h_slope < 0 and l_slope > 0 and retrace_ratio <= 0.50:
                    breakdown_lvl = l2["price"] + l_slope * (last_idx - l2["idx"])
                    add_cand(
                        "Bearish Pennant (Continuation)", "BEARISH", 83, breakdown_lvl,
                        f"Sharp downward flagpole ({_fmt(pole_high_bar['high'], current_price)} → {_fmt(pole_low_bar['low'], current_price)}) coiling into a tight pennant — watch breakdown & retest below {_fmt(breakdown_lvl, current_price)}.",
                        [
                            {"name": "Bear Pole", "color": "#f5b942", "style": "dashed", "width": 2,
                             "points": [{"time": pole_high_bar["time"], "value": _r(pole_high_bar["high"], current_price)}, {"time": pole_low_bar["time"], "value": _r(pole_low_bar["low"], current_price)}]},
                            {"name": "Pennant Upper", "color": "#ef4444", "style": "solid", "width": 2, "points": _tl_points(h1, h2, h_slope)},
                            {"name": "Pennant Lower", "color": "#10b981", "style": "solid", "width": 2, "points": _tl_points(l1, l2, l_slope)},
                        ],
                        consol_end, priority_bonus=3.0,
                    )

        # --- D. ASCENDING / DESCENDING TRIANGLE & RECTANGLE ---
        h_flat = abs(h2["price"] - h1["price"]) <= min(h1["price"] * 0.0028, atr_val * 0.75)
        l_flat = abs(l2["price"] - l1["price"]) <= min(l1["price"] * 0.0028, atr_val * 0.75)
        if h_flat and l_flat and (h2["price"] - l2["price"]) >= atr_val * 1.4:
            add_cand(
                f"Rectangle Consolidation ({bias} Breakout Watch)", bias, 77,
                h2["price"] if bias == "BULLISH" else l2["price"],
                f"Horizontal Rectangle between resistance {_fmt(h2['price'], current_price)} and support {_fmt(l2['price'], current_price)} — trade confirmed breakout & retest.",
                [
                    {"name": "Rectangle Top", "color": "#ef4444", "style": "dashed", "width": 2,
                     "points": [{"time": h1["time"], "value": _r(h2["price"], current_price)}, {"time": last_t, "value": _r(h2["price"], current_price)}]},
                    {"name": "Rectangle Bottom", "color": "#10b981", "style": "dashed", "width": 2,
                     "points": [{"time": l1["time"], "value": _r(l2["price"], current_price)}, {"time": last_t, "value": _r(l2["price"], current_price)}]},
                ],
                consol_end,
            )
        elif h_flat and l2["price"] > l1["price"] + atr_val * 0.55:
            add_cand(
                "Ascending Triangle (Bullish Continuation)", "BULLISH", 82, h2["price"],
                f"Flat resistance near {_fmt(h2['price'], current_price)} pressured by rising higher lows ({_fmt(l1['price'], current_price)} → {_fmt(l2['price'], current_price)}).",
                [
                    {"name": "Flat Resistance", "color": "#f59e0b", "style": "solid", "width": 2,
                     "points": [{"time": h1["time"], "value": _r(h2["price"], current_price)}, {"time": last_t, "value": _r(h2["price"], current_price)}]},
                    {"name": "Rising Support", "color": "#10b981", "style": "solid", "width": 2, "points": _tl_points(l1, l2, l_slope)},
                ],
                consol_end, priority_bonus=2.0,
            )
        elif l_flat and h2["price"] < h1["price"] - atr_val * 0.55:
            add_cand(
                "Descending Triangle (Bearish Continuation)", "BEARISH", 82, l2["price"],
                f"Flat support near {_fmt(l2['price'], current_price)} pressured by descending lower highs ({_fmt(h1['price'], current_price)} → {_fmt(h2['price'], current_price)}).",
                [
                    {"name": "Descending Resistance", "color": "#ef4444", "style": "solid", "width": 2, "points": _tl_points(h1, h2, h_slope)},
                    {"name": "Flat Support", "color": "#f59e0b", "style": "solid", "width": 2,
                     "points": [{"time": l1["time"], "value": _r(l2["price"], current_price)}, {"time": last_t, "value": _r(l2["price"], current_price)}]},
                ],
                consol_end, priority_bonus=2.0,
            )

    # --- E. BULLISH / INVERTED CUP & HANDLE ---
    if len(highs) >= 2 and len(lows) >= 2:
        h_left, h_right = highs[-2], highs[-1]
        cup_lows = [l for l in lows if h_left["idx"] < l["idx"] < h_right["idx"]]
        if cup_lows and abs(h_left["price"] - h_right["price"]) / max(h_left["price"], 1e-6) <= 0.005 and (h_right["idx"] - h_left["idx"]) >= 12:
            cup_bot = min(cup_lows, key=lambda x: x["price"])
            handle_low = min(c["low"] for c in recent[h_right["idx"]:])
            cup_depth = h_right["price"] - cup_bot["price"]
            if cup_depth >= atr_val * 1.8 and (h_right["price"] - handle_low) <= cup_depth * 0.42 and (n - 1 - h_right["idx"]) <= 14:
                add_cand(
                    "Bullish Cup & Handle", "BULLISH", 82, h_right["price"],
                    f"Rounded cup base at {_fmt(cup_bot['price'], current_price)} with shallow handle pullback — break above {_fmt(h_right['price'], current_price)} targets measured rally.",
                    [{"name": "Cup Rim", "color": "#10b981", "style": "dashed", "width": 2,
                      "points": [{"time": h_left["time"], "value": _r(h_right["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(h_right["price"], current_price)}]}],
                    h_right["idx"],
                )

        l_left, l_right = lows[-2], lows[-1]
        inv_highs = [h for h in highs if l_left["idx"] < h["idx"] < l_right["idx"]]
        if inv_highs and abs(l_left["price"] - l_right["price"]) / max(l_left["price"], 1e-6) <= 0.005 and (l_right["idx"] - l_left["idx"]) >= 12:
            cup_top = max(inv_highs, key=lambda x: x["price"])
            handle_hi = max(c["high"] for c in recent[l_right["idx"]:])
            cup_depth = cup_top["price"] - l_right["price"]
            if cup_depth >= atr_val * 1.8 and (handle_hi - l_right["price"]) <= cup_depth * 0.42 and (n - 1 - l_right["idx"]) <= 14:
                add_cand(
                    "Inverted / Bearish Cup & Handle", "BEARISH", 82, l_right["price"],
                    f"Rounded arch top at {_fmt(cup_top['price'], current_price)} with weak handle bounce — break below {_fmt(l_right['price'], current_price)} continues drop.",
                    [{"name": "Inverted Cup Rim", "color": "#ef4444", "style": "dashed", "width": 2,
                      "points": [{"time": l_left["time"], "value": _r(l_right["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(l_right["price"], current_price)}]}],
                    l_right["idx"],
                )

    return candidates


def detect_extended_chart_and_harmonic_patterns(
    recent: List[Dict[str, Any]],
    highs: List[Dict[str, Any]],
    lows: List[Dict[str, Any]],
    current_price: float,
    bias: str,
) -> Optional[Dict[str, Any]]:
    cands = collect_extended_chart_and_harmonic_candidates(recent, highs, lows, current_price, bias)
    if not cands:
        return None
    best = max(cands, key=lambda x: x["score"])
    return {"pattern": best["pattern"], "shapes": best["shapes"]}


# ============================================================================
# 4. BREAKOUT & RETEST + TRENDLINE CONTINUATION/BREAK DETECTOR
# ============================================================================

def detect_breakout_and_retest(
    candles: List[Dict[str, Any]],
    highs: List[Dict[str, Any]],
    lows: List[Dict[str, Any]],
    atr_val: float,
) -> Dict[str, Any]:
    """
    Checks for:
    1) Horizontal Breakout & Retest (S/R Flip)
    2) Trendline Break & Retest (Trend Shift)
    3) Trendline Continuation Pullback (Sell LH in downtrend / Buy HL in uptrend)
    """
    recent = candles[-80:] if len(candles) > 80 else candles
    if len(recent) < 15:
        return {"status": "WAITING", "type": "Awaiting Breakout/Retest", "direction": "NEUTRAL", "confirmed": False, "level": None}

    cur = recent[-1]["close"]
    tol = max(atr_val * 0.55, cur * 0.0012)

    # 1. Check Trendline Break & Retest or Trendline Continuation
    if len(highs) >= 2:
        h1, h2 = highs[-2], highs[-1]
        slope_h = (h2["price"] - h1["price"]) / max(1, h2["idx"] - h1["idx"])
        tl_now = h2["price"] + slope_h * ((len(recent) - 1) - h2["idx"])
        # Bullish trendline break + retest from above
        if slope_h < 0 and cur > tl_now:
            retested = any(c["low"] <= tl_now + tol and c["close"] >= tl_now - tol * 0.3 for c in recent[-5:])
            if retested:
                return {
                    "status": "CONFIRMED",
                    "type": "Bullish Trendline Break & Retest",
                    "direction": "BULLISH",
                    "confirmed": True,
                    "level": _r(tl_now, cur),
                }
        # Bearish trendline continuation (price rejecting descending resistance trendline)
        if slope_h < 0 and abs(cur - tl_now) <= tol * 1.4 and recent[-1]["high"] >= tl_now - tol * 0.5 and cur <= tl_now + tol * 0.2:
            return {
                "status": "CONFIRMED",
                "type": "Bearish Trendline Continuation Retest",
                "direction": "BEARISH",
                "confirmed": True,
                "level": _r(tl_now, cur),
            }

    if len(lows) >= 2:
        l1, l2 = lows[-2], lows[-1]
        slope_l = (l2["price"] - l1["price"]) / max(1, l2["idx"] - l1["idx"])
        tl_now = l2["price"] + slope_l * ((len(recent) - 1) - l2["idx"])
        # Bearish trendline break + retest from below
        if slope_l > 0 and cur < tl_now:
            retested = any(c["high"] >= tl_now - tol and c["close"] <= tl_now + tol * 0.3 for c in recent[-5:])
            if retested:
                return {
                    "status": "CONFIRMED",
                    "type": "Bearish Trendline Break & Retest",
                    "direction": "BEARISH",
                    "confirmed": True,
                    "level": _r(tl_now, cur),
                }
        # Bullish trendline continuation
        if slope_l > 0 and abs(cur - tl_now) <= tol * 1.4 and recent[-1]["low"] <= tl_now + tol * 0.5 and cur >= tl_now - tol * 0.2:
            return {
                "status": "CONFIRMED",
                "type": "Bullish Trendline Continuation Retest",
                "direction": "BULLISH",
                "confirmed": True,
                "level": _r(tl_now, cur),
            }

    # 2. Horizontal Support-to-Resistance Flip (Pullbacks on broken Support — Image 11)
    for l_piv in reversed(lows[:-1][-3:]):
        lvl = l_piv["price"]
        if cur < lvl and any(c["high"] >= lvl - tol and c["close"] < lvl for c in recent[-6:]):
            return {
                "status": "CONFIRMED",
                "type": "Bearish S/R Flip (Pullback on Broken Support)",
                "direction": "BEARISH",
                "confirmed": True,
                "level": _r(lvl, cur),
            }

    # 3. Horizontal Resistance-to-Support Flip (Breakout & Retest — Image 13)
    for h_piv in reversed(highs[:-1][-3:]):
        lvl = h_piv["price"]
        if cur > lvl and any(c["low"] <= lvl + tol and c["close"] > lvl for c in recent[-6:]):
            return {
                "status": "CONFIRMED",
                "type": "Bullish Breakout & Retest (R→S Flip)",
                "direction": "BULLISH",
                "confirmed": True,
                "level": _r(lvl, cur),
            }

    return {
        "status": "WAITING",
        "type": "Awaiting Clean Breakout & Retest (Do Not Chase)",
        "direction": "NEUTRAL",
        "confirmed": False,
        "level": None,
    }


# ============================================================================
# 5. STRICT 6-POINT A+ SNIPER CONFLUENCE GATE (MAX 7 SIGNALS / DAY)
# ============================================================================

def evaluate_sniper_confluence(
    bias: str,
    pattern_info: Dict[str, Any],
    candle_pats: Dict[str, Any],
    retest_info: Dict[str, Any],
    mtf_zones: Dict[str, Any],
    supertrend_dir: str,
    main_rr: float,
    validator_score: int,
    trendline_info: Optional[Dict[str, Any]] = None,
    rsi_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Trendline + RSI Driven 6-Point Sniper Quality Gate (NO VWAP / NO CHoCH-BOS dependency):
    - Primary Signal:   score >= 85%
    - Alternate Plan:   75% <= score <= 84%
    - Standby:          score < 75%
    """
    side_dir = "BULLISH" if bias == "BULLISH" else "BEARISH"
    checks = []
    score = 0

    # Check 1: Outer Trendline Direction & Trendline Retest/Break (25 pts)
    tl = trendline_info or {}
    tl_dir = tl.get("direction", "NEUTRAL")
    retest_ok = bool(retest_info.get("confirmed")) and retest_info.get("direction") == side_dir
    tl_aligned = (tl_dir == side_dir)
    c1_pass = tl_aligned or retest_ok
    if tl_aligned and retest_ok:
        score += 25
    elif retest_ok:
        score += 20
    elif tl_aligned:
        score += 17
    tl_detail = tl.get("detail") or retest_info.get("type", "Monitoring outer trendlines")
    if retest_ok and tl.get("detail"):
        tl_detail = f"{retest_info.get('type')} · {tl.get('detail')}"
    checks.append({
        "id": "trendline_retest",
        "label": "Trendline & Retest",
        "passed": c1_pass,
        "detail": tl_detail,
    })

    # Check 2: RSI (14) Momentum + RSI Slope + Higher-TF RSI (20 pts)
    ri = rsi_info or {}
    r_val = ri.get("rsi")
    r_htf = ri.get("htf_rsi")
    r_rising = ri.get("rising")
    rsi_ok = False
    rsi_pts = 0
    if r_val is not None:
        if side_dir == "BULLISH":
            if 44 <= r_val <= 68:
                rsi_pts += 12
                rsi_ok = True
            elif r_val < 44 and r_rising:
                rsi_pts += 11
                rsi_ok = True
            if r_rising:
                rsi_pts += 4
            if r_htf is not None and r_htf >= 48:
                rsi_pts += 4
        else:
            if 32 <= r_val <= 56:
                rsi_pts += 12
                rsi_ok = True
            elif r_val > 56 and (r_rising is False):
                rsi_pts += 11
                rsi_ok = True
            if r_rising is False:
                rsi_pts += 4
            if r_htf is not None and r_htf <= 52:
                rsi_pts += 4
    score += min(20, rsi_pts)
    c2_pass = rsi_ok and rsi_pts >= 14
    checks.append({
        "id": "rsi_momentum",
        "label": "RSI (14) + MTF RSI",
        "passed": c2_pass,
        "detail": f"RSI {r_val if r_val is not None else '--'} ({'Rising' if r_rising else 'Falling'}) · HTF RSI {r_htf if r_htf is not None else '--'}",
    })

    # Check 3: Chart / Flag / Harmonic Pattern aligned (20 pts)
    pat_dir = pattern_info.get("direction", "NEUTRAL")
    c3_pass = (pat_dir == side_dir) and pattern_info.get("name", "") not in ("Range Structure", "Consolidation")
    if c3_pass:
        score += 20
    checks.append({
        "id": "chart_pattern",
        "label": "Chart / Flag / Harmonic Pattern",
        "passed": c3_pass,
        "detail": pattern_info.get("name", "Scanning..."),
    })

    # Check 4: Candlestick Confirmation (15 pts)
    latest_c = candle_pats.get("latest")
    c4_pass = bool(candle_pats.get("has_confirmation")) and candle_pats.get("bias") == side_dir
    if c4_pass:
        score += 15
    checks.append({
        "id": "candle_confirm",
        "label": "Candlestick Confirmation",
        "passed": c4_pass,
        "detail": f"{latest_c['name']} ({latest_c['bars_ago']} bars ago)" if latest_c else "Waiting for Engulfing / Hammer / Pin Bar / Star",
    })

    # Check 5: Multi-Timeframe Demand / Supply Zone Alignment (10 pts)
    tf_active = mtf_zones.get("active", {})
    tf_1h = mtf_zones.get("h1", {})
    tf_1d = mtf_zones.get("d1", {})
    wanted_zone = "IN_DEMAND" if side_dir == "BULLISH" else "IN_SUPPLY"
    in_any_zone = any(z.get("price_in_zone") == wanted_zone for z in (tf_active, tf_1h, tf_1d))
    has_fvg = any(len(z.get("fvgs") or []) > 0 for z in (tf_active, tf_1h))
    c5_pass = in_any_zone or has_fvg
    if in_any_zone:
        score += 10
    elif has_fvg:
        score += 7
    zone_txt = (
        f"Price at {'Demand' if side_dir == 'BULLISH' else 'Supply'} Zone"
        if in_any_zone
        else (f"Active Imbalance · Watch {'Demand' if side_dir == 'BULLISH' else 'Supply'}" if has_fvg else "Mid-range — watch key S/R zone")
    )
    checks.append({
        "id": "mtf_zones",
        "label": "MTF Demand / Supply Zones",
        "passed": c5_pass,
        "detail": zone_txt,
    })

    # Check 6: Strict Risk-to-Reward > 3.0:1 (10 pts)
    c6_pass = main_rr > 3.0
    if c6_pass:
        score += 10
    checks.append({
        "id": "strict_rr",
        "label": "Strict Risk:Reward > 3:1",
        "passed": c6_pass,
        "detail": f"Main Target R:R {main_rr}:1 (> 3:1 Enforced)",
    })

    passed_count = sum(1 for c in checks if c["passed"])
    PRIMARY_MIN = 85
    ELITE_MIN = 90
    ALTERNATE_MIN = 75

    if score >= ELITE_MIN and c6_pass:
        tier = "PRIMARY"
        grade = f"PRIORITY ELITE ({score}% >= 90%)"
        status = "PRIMARY_SIGNAL"
        advice = f"Top Priority >= 90% Trendline + RSI + Order Flow signal ({score}%, R:R {main_rr}:1). Unlimited signals active."
    elif score >= PRIMARY_MIN and c6_pass:
        tier = "PRIMARY"
        grade = f"PRIMARY SIGNAL ({score}% > 84%)"
        status = "PRIMARY_SIGNAL"
        advice = f"Primary > 84% signal unlocked ({score}%, R:R {main_rr}:1). Official signal active."
    elif score >= ALTERNATE_MIN and c6_pass:
        tier = "ALTERNATE"
        grade = f"ALTERNATE PLAN ({score}% · 75–84%)"
        status = "ALTERNATE_SIGNAL"
        advice = f"Setup scored {score}% (75–84% band) — placed in Alternate Plan tab (or promoted to Primary if backtest >85%)."
    else:
        tier = "STANDBY"
        grade = f"STANDBY ({score}% < 75%)"
        status = "NO_SIGNAL_BELOW_75"
        missing = [c["label"] for c in checks if not c["passed"]][:3]
        advice = (
            f"Setup at {score}% (below 75% Alternate / >84% Primary threshold). "
            f"Waiting for: {', '.join(missing) if missing else 'Trendline + RSI + Liquidity alignment'}."
        )

    return {
        "confluence_score": score,
        "min_primary_score": PRIMARY_MIN,
        "min_elite_score": ELITE_MIN,
        "min_alternate_score": ALTERNATE_MIN,
        "min_required_score": PRIMARY_MIN,
        "tier": tier,
        "passed_count": passed_count,
        "total_checks": len(checks),
        "grade": grade,
        "status": status,
        "advice": advice,
        "unlimited_signals": True,
        "checks": checks,
    }
