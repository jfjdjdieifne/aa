#!/usr/bin/env python3
"""
MFE Model v2 — Michael's MSS + FVG + Entrapment (Relaxed)
==========================================================
Changes from v1:
  - Sweep detection on 1H timeframe (not just 5m)
  - Relaxed Entrapment: any EQH/EQL near FVG, not just between FVG and price
  - Relaxed MSS: body >= 50% (not 60%)
  - Sweep lookback=5 (not 3) for swing detection
"""
import numpy as np


def detect_mfe_setup(entry_data, bias, htf_data=None, current_ts_ms=None):
    """
    Detect MFE setup according to Michael (ICT).
    
    htf_data: 1H data dict for sweep detection
    """
    from ict_math_engine import (
        detect_mss, detect_fair_value_gaps, detect_equal_highs_lows,
        compute_displacement
    )
    from ict_sessions import classify_session
    
    result = {
        "found": False, "sweep": None, "mss": None, "fvg": None,
        "entrapment": None, "entry": None, "sl": None, "tp1": None,
        "avoid_reason": None, "confidence": 0, "detail": ""
    }
    
    n = entry_data.get("count", 0)
    if n < 50:
        result["avoid_reason"] = "Insufficient data"
        return result
    
    is_long = bias == "BULLISH"
    closes = entry_data["closes"]
    highs = entry_data["highs"]
    lows = entry_data["lows"]
    opens = entry_data["opens"]
    current_price = closes[-1]
    
    # ═══ AVOID: Strong trend ═══
    if n >= 20:
        move_20 = abs(closes[-1] - closes[-20]) / closes[-20] * 100
        if move_20 > 5:
            result["avoid_reason"] = f"Strong trend ({move_20:.1f}%)"
            return result
    
    # ═══ AVOID: Kill Zone ═══
    if current_ts_ms:
        sess = classify_session(current_ts_ms)
        if not sess["is_executable_window"]:
            result["avoid_reason"] = f"Outside KZ ({sess['session']})"
            return result
    
    # ═══ STEP 1: Liquidity Sweep on 1H or 5m ═══
    sweep_found = None
    
    # Try 1H first if available
    if htf_data and htf_data.get("count", 0) >= 20:
        htf_highs = htf_data["highs"]
        htf_lows = htf_data["lows"]
        htf_closes = htf_data["closes"]
        htf_n = htf_data["count"]
        
        lookback_1h = min(20, htf_n - 5)
        
        if is_long:
            for i in range(htf_n - lookback_1h, htf_n - 3):
                if i >= 5 and i < htf_n - 3:
                    is_swing = (htf_lows[i] <= min(htf_lows[max(0,i-5):i]) and 
                               htf_lows[i] <= min(htf_lows[i+1:min(htf_n,i+4)]))
                    if is_swing:
                        for j in range(i + 1, min(htf_n, i + 8)):
                            if htf_lows[j] < htf_lows[i] and htf_closes[j] > htf_lows[i]:
                                sweep_found = {
                                    "type": "SELL_SIDE_1H",
                                    "level": htf_lows[i],
                                    "wick_low": htf_lows[j],
                                    "sweep_candle": j,
                                    "timeframe": "1H"
                                }
                                break
                if sweep_found:
                    break
        else:
            for i in range(htf_n - lookback_1h, htf_n - 3):
                if i >= 5 and i < htf_n - 3:
                    is_swing = (htf_highs[i] >= max(htf_highs[max(0,i-5):i]) and 
                               htf_highs[i] >= max(htf_highs[i+1:min(htf_n,i+4)]))
                    if is_swing:
                        for j in range(i + 1, min(htf_n, i + 8)):
                            if htf_highs[j] > htf_highs[i] and htf_closes[j] < htf_highs[i]:
                                sweep_found = {
                                    "type": "BUY_SIDE_1H",
                                    "level": htf_highs[i],
                                    "wick_high": htf_highs[j],
                                    "sweep_candle": j,
                                    "timeframe": "1H"
                                }
                                break
                if sweep_found:
                    break
    
    # If no 1H sweep, try 5m
    if not sweep_found:
        lookback_5m = min(30, n - 10)
        
        if is_long:
            for i in range(n - lookback_5m, n - 5):
                if i >= 5 and i < n - 3:
                    is_swing = (lows[i] <= min(lows[max(0,i-5):i]) and 
                               lows[i] <= min(lows[i+1:min(n,i+4)]))
                    if is_swing:
                        for j in range(i + 1, min(n, i + 10)):
                            if lows[j] < lows[i] and closes[j] > lows[i]:
                                sweep_found = {
                                    "type": "SELL_SIDE_5M",
                                    "level": lows[i],
                                    "wick_low": lows[j],
                                    "sweep_candle": j,
                                    "timeframe": "5M"
                                }
                                break
                if sweep_found:
                    break
        else:
            for i in range(n - lookback_5m, n - 5):
                if i >= 5 and i < n - 3:
                    is_swing = (highs[i] >= max(highs[max(0,i-5):i]) and 
                               highs[i] >= max(highs[i+1:min(n,i+4)]))
                    if is_swing:
                        for j in range(i + 1, min(n, i + 10)):
                            if highs[j] > highs[i] and closes[j] < highs[i]:
                                sweep_found = {
                                    "type": "BUY_SIDE_5M",
                                    "level": highs[i],
                                    "wick_high": highs[j],
                                    "sweep_candle": j,
                                    "timeframe": "5M"
                                }
                                break
                if sweep_found:
                    break
    
    if not sweep_found:
        result["avoid_reason"] = "No Liquidity Sweep (1H or 5m)"
        return result
    result["sweep"] = sweep_found
    
    # ═══ STEP 2: MSS on 5m (relaxed: body >= 50%) ═══
    # Find MSS in last 20 bars (not necessarily after sweep)
    mss_found = None
    
    for i in range(max(0, n - 20), n):
        body = abs(closes[i] - opens[i])
        rng = highs[i] - lows[i]
        if rng <= 0:
            continue
        body_pct = body / rng
        
        if body_pct < 0.50:  # Relaxed from 60%
            continue
        
        if is_long:
            if i >= 5:
                recent_high = max(highs[max(0, i-5):i])
                if closes[i] > recent_high:
                    mss_found = {
                        "candle": i,
                        "idx_from_end": i - n,
                        "broken_level": recent_high,
                        "body_pct": body_pct,
                        "direction": "BULLISH"
                    }
                    break
        else:
            if i >= 5:
                recent_low = min(lows[max(0, i-5):i])
                if closes[i] < recent_low:
                    mss_found = {
                        "candle": i,
                        "idx_from_end": i - n,
                        "broken_level": recent_low,
                        "body_pct": body_pct,
                        "direction": "BEARISH"
                    }
                    break
    
    if not mss_found:
        result["avoid_reason"] = "No MSS (body >= 50%)"
        return result
    result["mss"] = mss_found
    
    # ═══ STEP 3: FVG near MSS ═══
    mss_idx = mss_found["candle"]
    fvg_found = None
    
    for i in range(max(0, mss_idx - 3), min(n, mss_idx + 5)):
        if i < 2:
            continue
        if is_long and lows[i] > highs[i-2]:
            fvg_found = {
                "type": "BULLISH",
                "top": lows[i],
                "bottom": highs[i-2],
                "ce": (lows[i] + highs[i-2]) / 2,
                "beginning": highs[i-2],
                "candle": i,
                "idx_from_end": i - n,
                "size": lows[i] - highs[i-2]
            }
            break
        elif not is_long and highs[i] < lows[i-2]:
            fvg_found = {
                "type": "BEARISH",
                "top": lows[i-2],
                "bottom": highs[i],
                "ce": (lows[i-2] + highs[i]) / 2,
                "beginning": lows[i-2],
                "candle": i,
                "idx_from_end": i - n,
                "size": lows[i-2] - highs[i]
            }
            break
    
    if not fvg_found:
        result["avoid_reason"] = "No FVG near MSS"
        return result
    
    # AVOID: Giant FVG
    atr_vals = [highs[j] - lows[j] for j in range(max(0, n-14), n)]
    atr14 = sum(atr_vals) / len(atr_vals) if atr_vals else current_price * 0.003
    if fvg_found["size"] > 3 * atr14:
        result["avoid_reason"] = f"FVG too large ({fvg_found['size']:.0f})"
        return result
    
    result["fvg"] = fvg_found
    
    # ═══ STEP 4: Entrapment (relaxed: any EQH/EQL near FVG) ═══
    fvg_idx = fvg_found["candle"]
    entrapment_found = None
    
    # Look for EQH/EQL in last 30 bars (relaxed from "between FVG and price")
    eq_data = {
        "highs": highs[max(0, n-30):],
        "lows": lows[max(0, n-30):],
        "closes": closes[max(0, n-30):],
        "count": min(30, n)
    }
    
    if eq_data["count"] >= 5:
        eq_result = detect_equal_highs_lows(eq_data, swing_window=2, tolerance_pct=0.003, lookback=20)
        
        if is_long:
            # EQL near or below FVG
            eql_clusters = eq_result.get("eql_clusters", [])
            for cluster in eql_clusters:
                level = cluster.get("level", 0)
                if level <= fvg_found["top"] * 1.002:  # Relaxed: near FVG
                    entrapment_found = {
                        "type": "EQL",
                        "level": level,
                        "touches": cluster.get("touch_count", 2),
                        "status": cluster.get("status", "UNSWEPT")
                    }
                    break
        else:
            eqh_clusters = eq_result.get("eqh_clusters", [])
            for cluster in eqh_clusters:
                level = cluster.get("level", 0)
                if level >= fvg_found["bottom"] * 0.998:  # Relaxed
                    entrapment_found = {
                        "type": "EQH",
                        "level": level,
                        "touches": cluster.get("touch_count", 2),
                        "status": cluster.get("status", "UNSWEPT")
                    }
                    break
    
    if not entrapment_found:
        result["avoid_reason"] = "No Entrapment (EQH/EQL near FVG)"
        return result
    
    entrapment_found["bait_taken"] = (entrapment_found.get("status") == "SWEPT")
    result["entrapment"] = entrapment_found
    
    # ═══ AVOID: Filled FVG ═══
    fvg_top = fvg_found["top"]
    fvg_bottom = fvg_found["bottom"]
    candles_inside = sum(1 for i in range(fvg_idx + 1, n) if fvg_bottom <= closes[i] <= fvg_top)
    if candles_inside > 5:
        result["avoid_reason"] = f"FVG filled ({candles_inside} candles)"
        return result
    
    # ═══ STEP 5: Entry, SL, TP ═══
    entry_price = fvg_found["beginning"]
    
    buffer = max(atr14 * 0.3, current_price * 0.002)
    if is_long:
        sl_price = sweep_found.get("wick_low", sweep_found["level"]) - buffer
    else:
        sl_price = sweep_found.get("wick_high", sweep_found["level"]) + buffer
    
    sl_dist = abs(entry_price - sl_price)
    
    if is_long:
        targets = sorted(set(h for h in highs if h > entry_price * 1.001))
        tp1_price = targets[0] if targets else entry_price * 1.01
    else:
        targets = sorted(set(l for l in lows if l < entry_price * 0.999), reverse=True)
        tp1_price = targets[0] if targets else entry_price * 0.99
    
    tp1_dist = abs(tp1_price - entry_price)
    rr = tp1_dist / sl_dist if sl_dist > 0 else 0
    
    if rr < 1.5:
        result["avoid_reason"] = f"R:R too low ({rr:.1f}:1)"
        return result
    
    # ═══ CONFIDENCE ═══
    confidence = 0.5
    if sweep_found: confidence += 0.1
    if mss_found and mss_found["body_pct"] > 0.75: confidence += 0.1
    if entrapment_found and entrapment_found.get("bait_taken"): confidence += 0.2
    elif entrapment_found: confidence += 0.1
    if candles_inside <= 2: confidence += 0.1
    if rr >= 2: confidence += 0.1
    confidence = min(confidence, 1.0)
    
    result["found"] = True
    result["entry"] = round(entry_price, 2)
    result["sl"] = round(sl_price, 2)
    result["tp1"] = round(tp1_price, 2)
    result["confidence"] = round(confidence, 2)
    result["detail"] = (
        f"MFE: Sweep@{sweep_found['level']:.0f}({sweep_found['timeframe']}) → "
        f"MSS@{mss_found['idx_from_end']}(body={mss_found['body_pct']:.0%}) → "
        f"FVG@{fvg_found['bottom']:.0f}-{fvg_found['top']:.0f} → "
        f"Entrap={entrapment_found['type']}@{entrapment_found['level']:.0f}"
        f"{' (BAIT!)' if entrapment_found.get('bait_taken') else ''} | "
        f"Entry={entry_price:.0f} SL={sl_price:.0f} TP1={tp1_price:.0f} R:R={rr:.1f}"
    )
    
    return result
