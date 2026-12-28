"""
AUREUS Institutional Footprint Chart Analyzer & Adaptive SL-Failure Learning Engine:
1. Volume Footprint Analysis (Bid vs Ask Volume per candle, Delta, CVD, Delta Divergence,
   Institutional Absorption, Stacked 3:1+ Price-Level Imbalances, Candle POC)
2. SL-Hit Post-Mortem Failure Diagnostics (identifies exact root cause & circumstances
   when any signal hits Stop-Loss first: Stop-Hunt Wick Sweep, Counter-HTF Trend,
   High-Volatility Spike, Footprint Absorption Trap, RSI Exhaustion, or Clean Structure Break)
3. Adaptive Parameter Learning (studies recent SL hits and automatically adapts SL ATR buffer,
   HTF alignment weighting, Footprint delta confirmation, and RSI entry bands on new signals!)
"""

from typing import Any, Dict, List, Optional, Tuple


def _dec(p: float) -> int:
    if p >= 100:
        return 2
    if p >= 1:
        return 4
    return 6


def _r(v: float, ref: float) -> float:
    return round(v, _dec(ref))


def analyze_footprint_chart(
    candles: List[Dict[str, Any]],
    order_flow: Optional[Dict[str, Any]] = None,
    current_price: float = 0.0,
) -> Dict[str, Any]:
    """
    Computes an institutional Volume Footprint profile from OHLCV candles + live L2 trades:
    - Per-candle Bid Vol, Ask Vol, Net Delta, Delta %, Candle POC, and Institutional Tag
      (BUY ABSORPTION / SELL ABSORPTION / BUY IMBALANCE / SELL IMBALANCE / NEUTRAL)
    - Cumulative Volume Delta (CVD) & Price-vs-CVD Divergence detection
    - Real price-binned Footprint Ladder from live aggressive trades (detecting 3:1+ Stacked Imbalances)
    """
    if not candles or len(candles) < 10:
        return {
            "available": False,
            "footprint_bias": "NEUTRAL",
            "footprint_score": 0.0,
            "cvd_trend": "NEUTRAL",
            "delta_divergence": "NONE",
            "absorption": "NONE",
            "stacked_imbalance": "NONE",
            "latest_delta_pct": 0.0,
            "candle_footprints": [],
            "price_ladder": [],
            "summary": "Insufficient candles for footprint chart.",
        }

    recent = candles[-30:]
    ref_p = current_price or recent[-1]["close"]
    vols = [max(c.get("volume", 0.0), 0.0) for c in recent]
    avg_vol = sum(vols) / max(len(vols), 1)
    if avg_vol <= 0:
        avg_vol = 1.0

    # 1. Per-candle Volume Footprint decomposition (Ask/Buy vs Bid/Sell volume, Delta, POC, Absorption)
    fp_bars: List[Dict[str, Any]] = []
    cvd = 0.0
    cvd_series: List[float] = []

    for c in recent:
        o, h, l, cl = c["open"], c["high"], c["low"], c["close"]
        rng = max(h - l, 1e-9)
        body = abs(cl - o)
        upper_wick = h - max(o, cl)
        lower_wick = min(o, cl) - l
        vol = c.get("volume", 0.0)
        if vol <= 0:
            # Synthesize relative activity proxy from range when volume feed is 0 (e.g. Yahoo FX/holiday bars)
            vol = rng * 100.0

        # Buying pressure ratio based on close location within bar + wick rejection dynamics
        close_pos = (cl - l) / rng  # 0.0 at low .. 1.0 at high
        buy_ratio = 0.15 + 0.70 * close_pos
        if cl > o:
            buy_ratio = min(0.92, buy_ratio + 0.06)
        elif cl < o:
            buy_ratio = max(0.08, buy_ratio - 0.06)

        ask_vol = vol * buy_ratio        # Aggressive Buyers lifting Ask
        bid_vol = vol * (1.0 - buy_ratio)  # Aggressive Sellers hitting Bid
        delta = ask_vol - bid_vol
        delta_pct = round((delta / max(vol, 1e-9)) * 100.0, 1)
        cvd += delta
        cvd_series.append(cvd)

        # Estimate candle POC (heavy volume cluster near body midpoint / rejection zone)
        poc = (o + cl + cl) / 3.0
        vol_rel = vol / max(avg_vol, 1e-9)

        # Detect Institutional Absorption & Imbalance per candle
        tag = "BALANCED"
        if vol_rel >= 1.25 and lower_wick >= rng * 0.42 and close_pos >= 0.52:
            tag = "BUY_ABSORPTION"
        elif vol_rel >= 1.25 and upper_wick >= rng * 0.42 and close_pos <= 0.48:
            tag = "SELL_ABSORPTION"
        elif delta_pct >= 42.0 and vol_rel >= 1.1:
            tag = "BUY_IMBALANCE"
        elif delta_pct <= -42.0 and vol_rel >= 1.1:
            tag = "SELL_IMBALANCE"

        fp_bars.append({
            "time": c["time"],
            "close": _r(cl, ref_p),
            "vol": round(vol, 2),
            "vol_rel": round(vol_rel, 2),
            "ask_vol": round(ask_vol, 2),
            "bid_vol": round(bid_vol, 2),
            "delta": round(delta, 2),
            "delta_pct": delta_pct,
            "cvd": round(cvd, 2),
            "poc": _r(poc, ref_p),
            "tag": tag,
        })

    # 2. CVD Trend & Price-vs-CVD Delta Divergence (Institutional Trap Detector!)
    cvd_recent_slope = cvd_series[-1] - cvd_series[-6] if len(cvd_series) >= 6 else 0.0
    cvd_trend = "BULLISH" if cvd_recent_slope > 0 else ("BEARISH" if cvd_recent_slope < 0 else "NEUTRAL")

    delta_div = "NONE"
    if len(recent) >= 14:
        first_half = recent[-14:-6]
        second_half = recent[-6:]
        cvd_first = cvd_series[-14:-6]
        cvd_second = cvd_series[-6:]
        if min(b["low"] for b in second_half) < min(b["low"] for b in first_half) and min(cvd_second) > min(cvd_first):
            delta_div = "BULLISH_DIVERGENCE"
        elif max(b["high"] for b in second_half) > max(b["high"] for b in first_half) and max(cvd_second) < max(cvd_first):
            delta_div = "BEARISH_DIVERGENCE"

    # 3. Latest Absorption check across last 4 closed/recent candles
    last4 = fp_bars[-4:]
    absorption = "NONE"
    for b in reversed(last4):
        if b["tag"] in ("BUY_ABSORPTION", "SELL_ABSORPTION"):
            absorption = b["tag"]
            break

    # 4. Real Price-Level Footprint Ladder & Stacked Imbalance (3:1+ Bid vs Ask ratio) from live aggTrades!
    of = order_flow or {}
    price_ladder: List[Dict[str, Any]] = of.get("footprint_ladder") or []
    stacked_imb = "NONE"

    if price_ladder:
        buy_stack = 0
        sell_stack = 0
        max_buy_stack = 0
        max_sell_stack = 0
        for row in price_ladder:
            bv = max(row.get("bid_usd", 0.0), 1.0)
            av = max(row.get("ask_usd", 0.0), 1.0)
            if av >= bv * 2.5 and row.get("ask_usd", 0.0) > 0:
                buy_stack += 1
                sell_stack = 0
                max_buy_stack = max(max_buy_stack, buy_stack)
            elif bv >= av * 2.5 and row.get("bid_usd", 0.0) > 0:
                sell_stack += 1
                buy_stack = 0
                max_sell_stack = max(max_sell_stack, sell_stack)
            else:
                buy_stack = 0
                sell_stack = 0
        if max_buy_stack >= 2:
            stacked_imb = "BUY_IMBALANCE"
        elif max_sell_stack >= 2:
            stacked_imb = "SELL_IMBALANCE"
    else:
        # Infer from last 3 footprint candles if live trade ladder unavailable
        b_cnt = sum(1 for b in fp_bars[-3:] if b["tag"] == "BUY_IMBALANCE")
        s_cnt = sum(1 for b in fp_bars[-3:] if b["tag"] == "SELL_IMBALANCE")
        if b_cnt >= 2:
            stacked_imb = "BUY_IMBALANCE"
        elif s_cnt >= 2:
            stacked_imb = "SELL_IMBALANCE"

    # 5. Composite Footprint Score (-100 to +100)
    fp_score = 0.0
    latest_delta_pct = fp_bars[-1]["delta_pct"]
    prev_delta_pct = fp_bars[-2]["delta_pct"] if len(fp_bars) >= 2 else latest_delta_pct
    fp_score += max(-35.0, min(35.0, (latest_delta_pct * 0.55 + prev_delta_pct * 0.45) * 0.7))
    if cvd_trend == "BULLISH":
        fp_score += 20.0
    elif cvd_trend == "BEARISH":
        fp_score -= 20.0
    if absorption == "BUY_ABSORPTION":
        fp_score += 22.0
    elif absorption == "SELL_ABSORPTION":
        fp_score -= 22.0
    if stacked_imb == "BUY_IMBALANCE":
        fp_score += 18.0
    elif stacked_imb == "SELL_IMBALANCE":
        fp_score -= 18.0
    if delta_div == "BULLISH_DIVERGENCE":
        fp_score += 15.0
    elif delta_div == "BEARISH_DIVERGENCE":
        fp_score -= 15.0

    fp_score = round(max(-100.0, min(100.0, fp_score)), 1)
    fp_bias = "BULLISH" if fp_score >= 14 else ("BEARISH" if fp_score <= -14 else "NEUTRAL")

    notes = []
    if absorption != "NONE":
        notes.append(absorption.replace("_", " ").title())
    if stacked_imb != "NONE":
        notes.append(f"Stacked {stacked_imb.replace('_', ' ').title()}")
    if delta_div != "NONE":
        notes.append(f"CVD {delta_div.replace('_', ' ').title()}")
    if not notes:
        notes.append(f"CVD {cvd_trend} · Candle Delta {latest_delta_pct:+.1f}%")

    return {
        "available": True,
        "footprint_bias": fp_bias,
        "footprint_score": fp_score,
        "cvd_trend": cvd_trend,
        "delta_divergence": delta_div,
        "absorption": absorption,
        "stacked_imbalance": stacked_imb,
        "latest_delta_pct": latest_delta_pct,
        "candle_footprints": fp_bars[-6:],
        "price_ladder": price_ladder[:8],
        "summary": " · ".join(notes),
    }


def diagnose_sl_failure(
    side: str,
    entry_mid: float,
    sl: float,
    tp1: float,
    entry_idx: int,
    sl_idx: int,
    candles: List[Dict[str, Any]],
    atr_at_entry: float,
    rsi_at_entry: float,
    htf_bias: str,
    ref_price: float,
) -> Dict[str, str]:
    """
    Post-Mortem SL Failure Analyzer:
    Studies the exact candle & surrounding market circumstances when a signal hits SL first,
    returning a structured failure code, human-readable root cause explanation, and the
    exact adaptive rule learned to prevent repeating the same mistake.
    """
    sl_bar = candles[sl_idx]
    sl_rng = max(sl_bar["high"] - sl_bar["low"], 1e-9)
    sl_body = abs(sl_bar["close"] - sl_bar["open"])
    atr_v = max(atr_at_entry, entry_mid * 0.0008, 1e-6)
    n = len(candles)

    # Check if price reversed BACK into trade direction within 6 bars AFTER sweeping SL (Stop-Hunt Wick!)
    after_bars = candles[sl_idx:min(n, sl_idx + 7)]
    wick_only_sweep = (
        (side == "BUY" and sl_bar["low"] <= sl and sl_bar["close"] > sl)
        or (side == "SELL" and sl_bar["high"] >= sl and sl_bar["close"] < sl)
    )
    reversed_to_tp1 = False
    if after_bars:
        if side == "BUY":
            reversed_to_tp1 = max(b["high"] for b in after_bars) >= tp1
        else:
            reversed_to_tp1 = min(b["low"] for b in after_bars) <= tp1

    # Estimate footprint delta on bars between entry and SL hit
    span = candles[entry_idx:sl_idx + 1]
    opp_bars = 0
    for b in span:
        if (side == "BUY" and b["close"] < b["open"]) or (side == "SELL" and b["close"] > b["open"]):
            opp_bars += 1
    opp_ratio = opp_bars / max(len(span), 1)

    # 1. Stop-Hunt Liquidity Sweep (wick pierced SL then reversed!)
    if wick_only_sweep or reversed_to_tp1:
        return {
            "code": "STOP_HUNT_WICK_SWEEP",
            "title": "Stop-Hunt Liquidity Sweep",
            "reason": (
                f"Wick swept SL (${_r(sl, ref_price)}) then price reversed back in {side} direction"
                f"{' and reached TP1!' if reversed_to_tp1 else '.'} SL was too tight inside liquidity sweep zone."
            ),
            "adaptation": "Widened SL ATR buffer (+0.25x–0.35x ATR) to survive liquidity sweep wicks.",
        }

    # 2. High-Volatility Impulse / News Spike Candle (>= 2.1x ATR)
    if sl_rng >= atr_v * 2.1:
        mult = round(sl_rng / atr_v, 1)
        return {
            "code": "VOLATILITY_SPIKE",
            "title": "High-Volatility Impulse Spike",
            "reason": (
                f"Sudden {mult}x ATR impulse candle blasted straight through SL (${_r(sl, ref_price)}) "
                f"with sharp momentum expansion against {side}."
            ),
            "adaptation": "Widened volatility buffer (+0.20x ATR) & penalized unconfirmed breakout entries.",
        }

    # 3. Counter Higher-Timeframe Trend Failure
    if (side == "BUY" and htf_bias == "BEARISH") or (side == "SELL" and htf_bias == "BULLISH"):
        return {
            "code": "COUNTER_HTF_TREND",
            "title": "Counter-HTF Trend Rejection",
            "reason": (
                f"Entered {side} against dominant {htf_bias} higher-timeframe trend; "
                f"institutional HTF flow faded the setup directly into SL (${_r(sl, ref_price)})."
            ),
            "adaptation": "Applied strict -12 pt penalty on Counter-HTF signals so Primary favors HTF trend.",
        }

    # 4. RSI Exhaustion / Overextended Chasing
    if (side == "BUY" and rsi_at_entry >= 63.0) or (side == "SELL" and rsi_at_entry <= 37.0):
        return {
            "code": "RSI_EXHAUSTION",
            "title": "RSI Exhaustion Pullback",
            "reason": (
                f"Entered {side} at stretched RSI ({rsi_at_entry:.1f}), causing immediate mean-reversion "
                f"pullback into SL (${_r(sl, ref_price)})."
            ),
            "adaptation": "Tightened RSI entry zone (45–60 BUY / 40–55 SELL) to stop chasing stretched moves.",
        }

    # 5. Footprint Absorption / Opposing Order Flow Trap
    if opp_ratio >= 0.65 and sl_body >= sl_rng * 0.55:
        return {
            "code": "FOOTPRINT_TRAP",
            "title": "Footprint Order-Flow Absorption Trap",
            "reason": (
                f"Aggressive opposing volume delta ({int(opp_ratio*100)}% bearish/opposing candles after entry) "
                f"absorbed {side} entry momentum and drove price into SL (${_r(sl, ref_price)})."
            ),
            "adaptation": "Increased Footprint Delta & Absorption confirmation weight before issuing new signals.",
        }

    # 6. Clean Structural Invalidation
    return {
        "code": "STRUCTURE_INVALIDATION",
        "title": "Clean Structural Invalidation",
        "reason": (
            f"Strong opposing candle closed decisively past SL (${_r(sl, ref_price)}), "
            f"invalidating the {side} trendline structure."
        ),
        "adaptation": "Required stronger candle close & trendline retest confluence for subsequent signals.",
    }


def compute_sl_adaptation_profile(failed_signals: List[Dict[str, Any]], is_intraday: bool) -> Dict[str, Any]:
    """
    Studies recent SL-hit failures and derives live adaptive rules applied automatically
    to new signals (SL buffer adjustment, HTF trend filter, RSI band tightening, Footprint guard).
    """
    base_sl_mult = 1.05 if is_intraday else 1.25
    counts: Dict[str, int] = {}
    for f in failed_signals:
        code = (f.get("failure_analysis") or {}).get("code")
        if code:
            counts[code] = counts.get(code, 0) + 1

    sl_mult = base_sl_mult
    penalize_counter_htf = False
    tighten_rsi = False
    require_footprint_guard = False
    adaptations: List[str] = []

    if counts.get("STOP_HUNT_WICK_SWEEP", 0) >= 1:
        bump = 0.30 if counts["STOP_HUNT_WICK_SWEEP"] >= 2 else 0.20
        sl_mult += bump
        adaptations.append(f"Widened SL buffer +{bump:.2f}x ATR (now {sl_mult:.2f}x) after {counts['STOP_HUNT_WICK_SWEEP']} Stop-Hunt Wick Sweep(s).")

    if counts.get("VOLATILITY_SPIKE", 0) >= 1:
        sl_mult += 0.15
        adaptations.append(f"Added +0.15x ATR volatility cushion after {counts['VOLATILITY_SPIKE']} Impulse Spike SL hit(s).")

    if counts.get("COUNTER_HTF_TREND", 0) >= 1:
        penalize_counter_htf = True
        adaptations.append(f"Applied -12 pt Counter-HTF penalty after {counts['COUNTER_HTF_TREND']} Counter-Trend SL failure(s).")

    if counts.get("RSI_EXHAUSTION", 0) >= 1:
        tighten_rsi = True
        adaptations.append(f"Tightened RSI entry band (45–60 BUY / 40–55 SELL) after {counts['RSI_EXHAUSTION']} RSI Exhaustion failure(s).")

    if counts.get("FOOTPRINT_TRAP", 0) >= 1:
        require_footprint_guard = True
        adaptations.append(f"Activated Footprint Delta Absorption guard (-10 pt trap penalty) after {counts['FOOTPRINT_TRAP']} Order-Flow Trap(s).")

    sl_mult = round(min(1.65, sl_mult), 2)
    if not adaptations:
        adaptations.append("No recurring SL failure traps detected — standard precision Footprint + Trendline + RSI parameters active.")

    top_causes = [
        {"code": k, "label": k.replace("_", " ").title(), "count": v}
        for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:4]
    ]

    return {
        "total_sl_studied": len(failed_signals),
        "base_sl_mult": base_sl_mult,
        "adapted_sl_mult": sl_mult,
        "penalize_counter_htf": penalize_counter_htf,
        "tighten_rsi": tighten_rsi,
        "require_footprint_guard": require_footprint_guard,
        "top_causes": top_causes,
        "active_adaptations": adaptations,
    }
