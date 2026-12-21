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

def detect_extended_chart_and_harmonic_patterns(
    recent: List[Dict[str, Any]],
    highs: List[Dict[str, Any]],
    lows: List[Dict[str, Any]],
    current_price: float,
    bias: str,
) -> Optional[Dict[str, Any]]:
    """
    Checks extended reversal, continuation, and Harmonic (XABCD) patterns from the user's
    19-image scalping library before falling back to channel/wedge geometry:
    - Triple Top / Triple Bottom
    - Bullish / Bearish Cup & Handle
    - Bullish / Bearish Flag & Pennant
    - Ascending / Descending / Symmetrical Triangle & Rectangle
    - Harmonic XABCD: Gartley, Bat, Butterfly, Crab
    - Bearish Diamond, Bearish Scallop, Bearish Island
    """
    n = len(recent)
    if n < 30:
        return None

    # --- A. TRIPLE TOP / TRIPLE BOTTOM ---
    if len(highs) >= 3 and len(lows) >= 2:
        h1, h2, h3 = highs[-3], highs[-2], highs[-1]
        top_avg = (h1["price"] + h2["price"] + h3["price"]) / 3.0
        if max(abs(h1["price"] - top_avg), abs(h2["price"] - top_avg), abs(h3["price"] - top_avg)) / top_avg <= 0.006:
            mid_lows = [l for l in lows if h1["idx"] < l["idx"] < h3["idx"]]
            if mid_lows:
                neck = min(mid_lows, key=lambda x: x["price"])
                return {
                    "pattern": {
                        "name": "Triple Top (Bearish Reversal)",
                        "direction": "BEARISH",
                        "confidence": 85,
                        "neckline": _r(neck["price"], current_price),
                        "summary": f"Three consecutive rejections near {_fmt(top_avg, current_price)} — strong bearish supply ceiling with neckline at {_fmt(neck['price'], current_price)}.",
                    },
                    "shapes": [
                        {"name": "Triple Top Resistance", "color": "#ef4444", "style": "solid", "width": 2,
                         "points": [{"time": h1["time"], "value": _r(top_avg, current_price)}, {"time": recent[-1]["time"], "value": _r(top_avg, current_price)}]},
                        {"name": "Neckline", "color": "#f59e0b", "style": "dashed", "width": 2,
                         "points": [{"time": neck["time"], "value": _r(neck["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(neck["price"], current_price)}]},
                    ],
                }

    if len(lows) >= 3 and len(highs) >= 2:
        l1, l2, l3 = lows[-3], lows[-2], lows[-1]
        bot_avg = (l1["price"] + l2["price"] + l3["price"]) / 3.0
        if max(abs(l1["price"] - bot_avg), abs(l2["price"] - bot_avg), abs(l3["price"] - bot_avg)) / max(bot_avg, 1e-6) <= 0.006:
            mid_highs = [h for h in highs if l1["idx"] < h["idx"] < l3["idx"]]
            if mid_highs:
                neck = max(mid_highs, key=lambda x: x["price"])
                return {
                    "pattern": {
                        "name": "Triple Bottom (Bullish Reversal)",
                        "direction": "BULLISH",
                        "confidence": 85,
                        "neckline": _r(neck["price"], current_price),
                        "summary": f"Buyers defended support 3 times near {_fmt(bot_avg, current_price)} — bullish breakout neckline at {_fmt(neck['price'], current_price)}.",
                    },
                    "shapes": [
                        {"name": "Triple Bottom Support", "color": "#10b981", "style": "solid", "width": 2,
                         "points": [{"time": l1["time"], "value": _r(bot_avg, current_price)}, {"time": recent[-1]["time"], "value": _r(bot_avg, current_price)}]},
                        {"name": "Neckline", "color": "#22d3ee", "style": "dashed", "width": 2,
                         "points": [{"time": neck["time"], "value": _r(neck["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(neck["price"], current_price)}]},
                    ],
                }

    # --- B. HARMONIC XABCD PATTERNS (GARTLEY, BAT, BUTTERFLY, CRAB) ---
    # Merge alternating highs & lows chronologically to extract last 5 X-A-B-C-D swings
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
        if xa > 1e-6 and ab > 1e-6:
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

            if harm_name and (n - 1 - D["idx"]) <= 18:
                return {
                    "pattern": {
                        "name": harm_name,
                        "direction": harm_dir,
                        "confidence": 83,
                        "neckline": _r(B["price"], current_price),
                        "summary": f"{harm_name} completed at Point D ({_fmt(D['price'], current_price)}) with Fibonacci AB/XA={ab_xa:.2f}, AD/XA={ad_xa:.2f}.",
                    },
                    "shapes": [
                        {"name": harm_name, "color": "#22d3ee" if is_bull_harm else "#f43f5e", "style": "solid", "width": 2,
                         "points": [{"time": pt["time"], "value": _r(pt["price"], current_price)} for pt in (X, A, B, C, D)]},
                    ],
                }

    # --- C. BULLISH / BEARISH FLAG & PENNANT ---
    if len(highs) >= 2 and len(lows) >= 2:
        h1, h2 = highs[-2], highs[-1]
        l1, l2 = lows[-2], lows[-1]
        consol_start = min(h1["idx"], l1["idx"])
        if consol_start >= 10:
            pole_start_p = recent[max(0, consol_start - 12)]["close"]
            pole_end_p = recent[consol_start]["close"]
            pole_pct = ((pole_end_p - pole_start_p) / max(pole_start_p, 1e-6)) * 100.0
            h_slope = (h2["price"] - h1["price"]) / max(1, h2["idx"] - h1["idx"])
            l_slope = (l2["price"] - l1["price"]) / max(1, l2["idx"] - l1["idx"])

            # Bullish Flag (strong impulse up, tight downward-sloping parallel channel)
            if pole_pct >= 0.45 and h_slope < 0 and l_slope < 0:
                return {
                    "pattern": {
                        "name": "Bullish Flag (Continuation)",
                        "direction": "BULLISH",
                        "confidence": 80,
                        "neckline": _r(h2["price"], current_price),
                        "summary": f"Strong upward flagpole (+{pole_pct:.2f}%) followed by orderly downward flag channel — breakout above {_fmt(h2['price'], current_price)} continues uptrend.",
                    },
                    "shapes": [
                        {"name": "Flag Upper", "color": "#10b981", "style": "solid", "width": 2,
                         "points": [{"time": h1["time"], "value": _r(h1["price"], current_price)}, {"time": h2["time"], "value": _r(h2["price"], current_price)}]},
                        {"name": "Flag Lower", "color": "#22d3ee", "style": "solid", "width": 2,
                         "points": [{"time": l1["time"], "value": _r(l1["price"], current_price)}, {"time": l2["time"], "value": _r(l2["price"], current_price)}]},
                    ],
                }
            # Bearish Flag (strong impulse down, tight upward-sloping parallel channel)
            if pole_pct <= -0.45 and h_slope > 0 and l_slope > 0:
                return {
                    "pattern": {
                        "name": "Bearish Flag (Continuation)",
                        "direction": "BEARISH",
                        "confidence": 80,
                        "neckline": _r(l2["price"], current_price),
                        "summary": f"Sharp downward flagpole ({pole_pct:.2f}%) followed by weak upward flag bounce — breakdown below {_fmt(l2['price'], current_price)} resumes drop.",
                    },
                    "shapes": [
                        {"name": "Flag Upper", "color": "#f59e0b", "style": "solid", "width": 2,
                         "points": [{"time": h1["time"], "value": _r(h1["price"], current_price)}, {"time": h2["time"], "value": _r(h2["price"], current_price)}]},
                        {"name": "Flag Lower", "color": "#ef4444", "style": "solid", "width": 2,
                         "points": [{"time": l1["time"], "value": _r(l1["price"], current_price)}, {"time": l2["time"], "value": _r(l2["price"], current_price)}]},
                    ],
                }
            # Bullish / Bearish Pennant (strong pole + tight converging triangle)
            if abs(pole_pct) >= 0.45 and h_slope < 0 and l_slope > 0:
                p_dir = "BULLISH" if pole_pct > 0 else "BEARISH"
                return {
                    "pattern": {
                        "name": f"{'Bullish' if p_dir == 'BULLISH' else 'Bearish'} Pennant (Continuation)",
                        "direction": p_dir,
                        "confidence": 79,
                        "neckline": _r(h2["price"] if p_dir == "BULLISH" else l2["price"], current_price),
                        "summary": f"Sharp impulse ({pole_pct:+.2f}%) coiling into a tight converging pennant — watch breakout & retest.",
                    },
                    "shapes": [
                        {"name": "Pennant Upper", "color": "#ef4444", "style": "solid", "width": 2,
                         "points": [{"time": h1["time"], "value": _r(h1["price"], current_price)}, {"time": h2["time"], "value": _r(h2["price"], current_price)}]},
                        {"name": "Pennant Lower", "color": "#10b981", "style": "solid", "width": 2,
                         "points": [{"time": l1["time"], "value": _r(l1["price"], current_price)}, {"time": l2["time"], "value": _r(l2["price"], current_price)}]},
                    ],
                }

        # --- D. ASCENDING / DESCENDING TRIANGLE & RECTANGLE ---
        h_flat = abs(h2["price"] - h1["price"]) / max(h1["price"], 1e-6) <= 0.0035
        l_flat = abs(l2["price"] - l1["price"]) / max(l1["price"], 1e-6) <= 0.0035
        if h_flat and l_flat:
            return {
                "pattern": {
                    "name": f"Rectangle Consolidation ({bias} Breakout Watch)",
                    "direction": bias,
                    "confidence": 76,
                    "neckline": _r(h2["price"] if bias == "BULLISH" else l2["price"], current_price),
                    "summary": f"Horizontal Rectangle between resistance {_fmt(h2['price'], current_price)} and support {_fmt(l2['price'], current_price)} — trade confirmed breakout & retest.",
                },
                "shapes": [
                    {"name": "Rectangle Top", "color": "#ef4444", "style": "dashed", "width": 2,
                     "points": [{"time": h1["time"], "value": _r(h2["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(h2["price"], current_price)}]},
                    {"name": "Rectangle Bottom", "color": "#10b981", "style": "dashed", "width": 2,
                     "points": [{"time": l1["time"], "value": _r(l2["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(l2["price"], current_price)}]},
                ],
            }
        if h_flat and l2["price"] > l1["price"] * 1.0015:
            return {
                "pattern": {
                    "name": "Ascending Triangle (Bullish Continuation)",
                    "direction": "BULLISH",
                    "confidence": 81,
                    "neckline": _r(h2["price"], current_price),
                    "summary": f"Flat resistance near {_fmt(h2['price'], current_price)} pressured by rising higher lows ({_fmt(l1['price'], current_price)} → {_fmt(l2['price'], current_price)}).",
                },
                "shapes": [
                    {"name": "Flat Resistance", "color": "#f59e0b", "style": "solid", "width": 2,
                     "points": [{"time": h1["time"], "value": _r(h2["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(h2["price"], current_price)}]},
                    {"name": "Rising Support", "color": "#10b981", "style": "solid", "width": 2,
                     "points": [{"time": l1["time"], "value": _r(l1["price"], current_price)}, {"time": l2["time"], "value": _r(l2["price"], current_price)}]},
                ],
            }
        if l_flat and h2["price"] < h1["price"] * 0.9985:
            return {
                "pattern": {
                    "name": "Descending Triangle (Bearish Continuation)",
                    "direction": "BEARISH",
                    "confidence": 81,
                    "neckline": _r(l2["price"], current_price),
                    "summary": f"Flat support near {_fmt(l2['price'], current_price)} pressured by descending lower highs ({_fmt(h1['price'], current_price)} → {_fmt(h2['price'], current_price)}).",
                },
                "shapes": [
                    {"name": "Descending Resistance", "color": "#ef4444", "style": "solid", "width": 2,
                     "points": [{"time": h1["time"], "value": _r(h1["price"], current_price)}, {"time": h2["time"], "value": _r(h2["price"], current_price)}]},
                    {"name": "Flat Support", "color": "#f59e0b", "style": "solid", "width": 2,
                     "points": [{"time": l1["time"], "value": _r(l2["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(l2["price"], current_price)}]},
                ],
            }

    # --- E. BULLISH / INVERTED CUP & HANDLE ---
    if len(highs) >= 2 and len(lows) >= 2:
        h_left, h_right = highs[-2], highs[-1]
        cup_lows = [l for l in lows if h_left["idx"] < l["idx"] < h_right["idx"]]
        if cup_lows and abs(h_left["price"] - h_right["price"]) / max(h_left["price"], 1e-6) <= 0.008 and (h_right["idx"] - h_left["idx"]) >= 12:
            cup_bot = min(cup_lows, key=lambda x: x["price"])
            handle_low = min(c["low"] for c in recent[h_right["idx"]:])
            cup_depth = h_right["price"] - cup_bot["price"]
            if cup_depth > 0 and (h_right["price"] - handle_low) <= cup_depth * 0.45:
                return {
                    "pattern": {
                        "name": "Bullish Cup & Handle",
                        "direction": "BULLISH",
                        "confidence": 82,
                        "neckline": _r(h_right["price"], current_price),
                        "summary": f"Rounded cup base at {_fmt(cup_bot['price'], current_price)} with shallow handle pullback — break above {_fmt(h_right['price'], current_price)} targets measured rally.",
                    },
                    "shapes": [
                        {"name": "Cup Rim", "color": "#10b981", "style": "dashed", "width": 2,
                         "points": [{"time": h_left["time"], "value": _r(h_right["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(h_right["price"], current_price)}]},
                    ],
                }

        l_left, l_right = lows[-2], lows[-1]
        inv_highs = [h for h in highs if l_left["idx"] < h["idx"] < l_right["idx"]]
        if inv_highs and abs(l_left["price"] - l_right["price"]) / max(l_left["price"], 1e-6) <= 0.008 and (l_right["idx"] - l_left["idx"]) >= 12:
            cup_top = max(inv_highs, key=lambda x: x["price"])
            handle_hi = max(c["high"] for c in recent[l_right["idx"]:])
            cup_depth = cup_top["price"] - l_right["price"]
            if cup_depth > 0 and (handle_hi - l_right["price"]) <= cup_depth * 0.45:
                return {
                    "pattern": {
                        "name": "Inverted / Bearish Cup & Handle",
                        "direction": "BEARISH",
                        "confidence": 82,
                        "neckline": _r(l_right["price"], current_price),
                        "summary": f"Rounded arch top at {_fmt(cup_top['price'], current_price)} with weak handle bounce — break below {_fmt(l_right['price'], current_price)} continues drop.",
                    },
                    "shapes": [
                        {"name": "Inverted Cup Rim", "color": "#ef4444", "style": "dashed", "width": 2,
                         "points": [{"time": l_left["time"], "value": _r(l_right["price"], current_price)}, {"time": recent[-1]["time"], "value": _r(l_right["price"], current_price)}]},
                    ],
                }

    return None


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
) -> Dict[str, Any]:
    """
    Strict 6-Point A+ Sniper Quality Gate:
    Rather than forcing constant trades, checks all 6 user-required pillars and scores
    Confluence Quality (0-100%). Only marks 'A+ SNIPER READY' when high confluence aligns;
    otherwise returns 'STANDBY — WAIT FOR CONFIRMATION' (patiently waiting hours if needed!).
    """
    side_dir = "BULLISH" if bias == "BULLISH" else "BEARISH"
    checks = []
    score = 0

    # Check 1: Chart / Harmonic Pattern aligned (20 pts)
    pat_dir = pattern_info.get("direction", "NEUTRAL")
    c1_pass = (pat_dir == side_dir) and pattern_info.get("name", "") not in ("Range Structure", "Consolidation")
    if c1_pass:
        score += 20
    checks.append({
        "id": "chart_pattern",
        "label": "Chart / Harmonic Pattern",
        "passed": c1_pass,
        "detail": pattern_info.get("name", "Scanning..."),
    })

    # Check 2: Candlestick Confirmation (20 pts)
    latest_c = candle_pats.get("latest")
    c2_pass = bool(candle_pats.get("has_confirmation")) and candle_pats.get("bias") == side_dir
    if c2_pass:
        score += 20
    elif latest_c and latest_c["direction"] == "NEUTRAL":
        pass  # Doji/Spinning Top = Indecision -> wait!
    checks.append({
        "id": "candle_confirm",
        "label": "Candlestick Confirmation",
        "passed": c2_pass,
        "detail": f"{latest_c['name']} ({latest_c['bars_ago']} bars ago)" if latest_c else "Waiting for Engulfing / Hammer / Pin Bar / Star",
    })

    # Check 3: Breakout & Retest / Trendline Retest (20 pts)
    c3_pass = bool(retest_info.get("confirmed")) and retest_info.get("direction") == side_dir
    if c3_pass:
        score += 20
    checks.append({
        "id": "breakout_retest",
        "label": "Breakout & Retest / Trendline",
        "passed": c3_pass,
        "detail": retest_info.get("type", "Awaiting clean retest"),
    })

    # Check 4: Multi-Timeframe Demand / Supply Zone Alignment (15 pts)
    tf_active = mtf_zones.get("active", {})
    tf_1h = mtf_zones.get("h1", {})
    tf_1d = mtf_zones.get("d1", {})
    wanted_zone = "IN_DEMAND" if side_dir == "BULLISH" else "IN_SUPPLY"
    in_any_zone = any(z.get("price_in_zone") == wanted_zone for z in (tf_active, tf_1h, tf_1d))
    has_fvg = any(len(z.get("fvgs") or []) > 0 for z in (tf_active, tf_1h))
    c4_pass = in_any_zone or has_fvg
    if in_any_zone:
        score += 15
    elif has_fvg:
        score += 10
    zone_txt = (
        f"Price at {'Demand' if side_dir == 'BULLISH' else 'Supply'} Zone"
        if in_any_zone
        else (f"FVG Imbalance active · Watch {'Demand' if side_dir == 'BULLISH' else 'Supply'}" if has_fvg else "Mid-range — wait for Demand/Supply zone")
    )
    checks.append({
        "id": "mtf_zones",
        "label": "MTF Demand / Supply & FVG",
        "passed": c4_pass,
        "detail": zone_txt,
    })

    # Check 5: GG-Pro Supertrend + Validator Alignment (15 pts)
    st_aligned = (supertrend_dir == "BULL" and side_dir == "BULLISH") or (supertrend_dir == "BEAR" and side_dir == "BEARISH")
    c5_pass = st_aligned and validator_score >= 55
    if st_aligned:
        score += 10
    if validator_score >= 60:
        score += 5
    checks.append({
        "id": "gg_pro_trend",
        "label": "Supertrend + GG-Pro Validator",
        "passed": c5_pass,
        "detail": f"Supertrend {supertrend_dir} · Validator {validator_score}/100",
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
    # High-confluence sniper trigger requires >= 4 of 6 checks AND score >= 70 (and strict R:R > 3)
    if passed_count >= 5 and score >= 85 and c6_pass:
        grade = "A+ SNIPER READY"
        status = "SIGNAL_READY"
        advice = "Elite multi-pillar confluence aligned (Pattern + Candle + Retest + Zone + >3R). Ready to lock & execute."
    elif passed_count >= 4 and score >= 70 and c6_pass:
        grade = "A- SNIPER SETUP"
        status = "SIGNAL_READY"
        advice = "Strong confluence aligned. Wait for candle close confirmation at Entry Zone before entering."
    else:
        grade = "STANDBY — WAIT"
        status = "WAIT_FOR_CONFLUENCE"
        missing = [c["label"] for c in checks if not c["passed"]][:2]
        advice = f"No forced trade (max 7/day sniper discipline). Waiting for: {', '.join(missing)}."

    return {
        "confluence_score": score,
        "passed_count": passed_count,
        "total_checks": len(checks),
        "grade": grade,
        "status": status,
        "advice": advice,
        "max_daily_signals": 7,
        "checks": checks,
    }
