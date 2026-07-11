# -*- coding: utf-8 -*-
"""
confluence_engine.py v2 — Michael's Brain (بعد التحقيق المجهري)
════════════════════════════════════════════════════════════════
الإصلاحات بعد اكتشاف إنو v1 كان:
  1. يشوف displacement/MSS من ساعات قبل الـ KZ (مش من الـ KZ!)
  2. يدخل بـ market price (مش عند PD Array)
  3. الـ +$2.27 كان بالصدفة — مش تحليل صحيح

v2: كل عنصر لازم يكون FRESH (من الـ KZ) + Entry عند PD Array فقط.

الـ 4 إصلاحات:
  ✅ FIX 1: Displacement = LAST 6 BARS ONLY (30 دقيقة)
  ✅ FIX 2: MSS = LAST 10 BARS ONLY (50 دقيقة)
  ✅ FIX 3: Entry = PD Array ONLY (FVG CE أو OB mid) — ما في market entry
  ✅ FIX 4: لو ما في PD Array قريب (0.5%) → NO TRADE فوراً
"""
import numpy as np
from ict_math_engine import (
    compute_displacement, detect_fair_value_gaps, detect_mss,
    detect_order_blocks, find_structural_sl_anchors, find_tp_targets,
    compute_premium_discount,
)
from ict_sessions import classify_session


def compute_confluence(entry_data, bias, current_ts_ms=None, htf_data_sources=None):
    """Confluence Score v2 — عناصر FRESH + entry عند PD Array فقط."""
    if bias not in ("BULLISH", "BEARISH"):
        return {"score": 0, "status": "NO_TRADE", "elements": [], "plan": None,
                "narrative": "No directional bias.", "met_count": 0}
    
    is_long = bias == "BULLISH"
    n = entry_data.get("count", len(entry_data.get("closes", [])))
    if n < 50:
        return {"score": 0, "status": "NO_TRADE", "elements": [], "plan": None,
                "narrative": "Insufficient data.", "met_count": 0}
    
    current_price = float(entry_data["closes"][-1])
    elements = []
    
    # ═══════════════════════════════════════════════════════════
    #  ELEMENT 1: DISPLACEMENT (0.25) — FIX 1: LAST 6 BARS ONLY
    # ═══════════════════════════════════════════════════════════
    # مايكل: "The setup must FORM during the Kill Zone."
    # v1 كان: lookback=20 (100 دقيقة = ساعات قبل KZ!)
    # v2: lookback=6 (30 دقيقة = داخل KZ فقط)
    disp = compute_displacement(entry_data, lookback=6)
    last_disp = disp.get("most_recent_displacement")
    
    if last_disp:
        agrees = (last_disp["direction"] == "BULLISH" and is_long) or \
                 (last_disp["direction"] == "BEARISH" and not is_long)
        recency = abs(last_disp["index_from_end"])
        if agrees and recency <= 6:
            quality = last_disp.get("body_pct", 50) / 100
            recency_f = max(0.5, 1.0 - recency * 0.08)
            disp_score = recency_f * (0.5 + quality * 0.5)
            disp_detail = (f"{last_disp['direction']}@{last_disp['index_from_end']} "
                          f"(body={last_disp['body_pct']}%, {recency} bars ago)")
        else:
            disp_score = 0
            disp_detail = (f"{last_disp['direction']}@{last_disp['index_from_end']} "
                          f"{'OPPOSES' if not agrees else 'too old'}")
    else:
        disp_score = 0
        disp_detail = "No displacement in last 6 bars"
    
    elements.append({"name": "DISPLACEMENT", "met": disp_score > 0.3,
                     "weight": 0.25, "weighted": disp_score * 0.25,
                     "detail": disp_detail, "raw_score": disp_score})
    
    # ═══════════════════════════════════════════════════════════
    #  ELEMENT 2: MSS/CHoCH (0.25) — FIX 2: LAST 10 BARS ONLY
    # ═══════════════════════════════════════════════════════════
    # مايكل: "Wait for a Market Structure Shift on the lower timeframe."
    # v1 كان: يشوف كل الـ breaks (من بداية البيانات!)
    # v2: last 10 bars بس (50 دقيقة = داخل/قريب من KZ)
    mss = detect_mss(entry_data, swing_window=2)
    all_breaks = mss.get("breaks_found", [])
    recent_breaks = [b for b in all_breaks
                     if abs(b.get("break_candle_index_from_end", -99)) <= 10]
    
    agreeing_breaks = [b for b in recent_breaks if
                       (b["direction"] == "BULLISH" and is_long) or
                       (b["direction"] == "BEARISH" and not is_long)]
    
    if agreeing_breaks:
        last_mss = agreeing_breaks[-1]
        recency = abs(last_mss["break_candle_index_from_end"])
        recency_f = max(0.3, 1.0 - recency * 0.04)
        has_disp = last_mss.get("displacement_confirmed", False)
        has_sweep = last_mss.get("prior_sweep", {}).get("genuine_reversal_sweep", False)
        mss_score = recency_f
        if has_disp: mss_score = min(mss_score * 1.2, 1.0)
        if has_sweep: mss_score = min(mss_score * 1.1, 1.0)
        mss_detail = (f"{last_mss['direction']}@{last_mss['break_candle_index_from_end']} "
                     f"(disp={has_disp}, sweep={has_sweep})")
    else:
        opposing = [b for b in recent_breaks if
                   (b["direction"] == "BEARISH" and is_long) or
                   (b["direction"] == "BULLISH" and not is_long)]
        if opposing and abs(opposing[-1]["break_candle_index_from_end"]) < 5:
            mss_score = 0
            mss_detail = f"OPPOSING MSS@{opposing[-1]['break_candle_index_from_end']} — RED FLAG"
        else:
            mss_score = 0
            mss_detail = "No recent agreeing MSS (last 10 bars)"
    
    elements.append({"name": "MSS/CHoCH", "met": mss_score > 0.3,
                     "weight": 0.25, "weighted": mss_score * 0.25,
                     "detail": mss_detail, "raw_score": mss_score})
    
    # ═══════════════════════════════════════════════════════════
    #  ELEMENT 3: FVG (0.20)
    # ═══════════════════════════════════════════════════════════
    fvgs = detect_fair_value_gaps(entry_data, lookback=30, require_displacement=False)
    bull_fvgs = [f for f in fvgs.get("bullish_fvgs", []) if f.get("filled_pct", 100) < 60]
    bear_fvgs = [f for f in fvgs.get("bearish_fvgs", []) if f.get("filled_pct", 100) < 60]
    agreeing_fvgs = bull_fvgs if is_long else bear_fvgs
    
    if agreeing_fvgs:
        nearest = min(agreeing_fvgs, key=lambda f: abs(f.get("ce", 0) - current_price))
        fvg_dist = abs(nearest["ce"] - current_price) / current_price * 100
        unfilled = 100 - nearest.get("filled_pct", 100)
        proximity = max(0, 1.0 - fvg_dist / 2.0)
        fvg_score = proximity * (unfilled / 100)
        if nearest.get("displacement_confirmed"):
            fvg_score = min(fvg_score * 1.3, 1.0)
        in_fvg = nearest.get("bottom", 0) <= current_price <= nearest.get("top", 999999)
        near_fvg = fvg_dist < 0.3
        if in_fvg: fvg_score = min(fvg_score + 0.3, 1.0)
        elif near_fvg: fvg_score = min(fvg_score + 0.15, 1.0)
        fvg_detail = (f"{'BULL' if is_long else 'BEAR'} FVG@{nearest['index_from_end']} "
                     f"CE={nearest['ce']:.0f} ({fvg_dist:.2f}% away, "
                     f"{nearest.get('filled_pct', 0)}% filled"
                     f"{', IN FVG!' if in_fvg else ', near' if near_fvg else ''})")
    else:
        fvg_score = 0
        fvg_detail = "No agreeing unfilled FVG"
    
    elements.append({"name": "FVG", "met": fvg_score > 0.25,
                     "weight": 0.20, "weighted": fvg_score * 0.20,
                     "detail": fvg_detail, "raw_score": fvg_score})
    
    # ═══════════════════════════════════════════════════════════
    #  ELEMENT 4: OB/SWEEP (0.15)
    # ═══════════════════════════════════════════════════════════
    obs = detect_order_blocks(entry_data, lookback=40)
    agreeing_obs = obs.get("bullish_obs", []) if is_long else obs.get("bearish_obs", [])
    
    ob_score = 0
    ob_detail = ""
    if agreeing_obs:
        nearest_ob = min(agreeing_obs,
                        key=lambda o: abs((o["top"] + o["bottom"]) / 2 - current_price))
        ob_dist = abs((nearest_ob["top"] + nearest_ob["bottom"]) / 2 - current_price) / current_price * 100
        ob_score = max(0, 1.0 - ob_dist / 3.0) * 0.6
        if nearest_ob.get("engulf_confirmed"): ob_score += 0.15
        if nearest_ob.get("fvg_nearby"): ob_score += 0.15
        if nearest_ob.get("tested_count", 0) <= 1: ob_score += 0.1
        ob_score = min(ob_score, 1.0)
        ob_detail = f"{'BULL' if is_long else 'BEAR'} OB@{nearest_ob['index_from_end']} ({ob_dist:.2f}% away)"
    else:
        ob_detail = "No agreeing OB"
    
    # Sweep check (last 15 bars)
    sweep_score = 0
    if n > 15:
        r_lows = entry_data["lows"][-15:]
        r_highs = entry_data["highs"][-15:]
        if is_long:
            min_low_early = min(r_lows[:10])
            if min(r_lows[-5:]) > min_low_early and min(r_lows[5:12]) <= min_low_early * 1.001:
                sweep_score = 0.6
                ob_detail += " + SWEEP↑"
        else:
            max_high_early = max(r_highs[:10])
            if max(r_highs[-5:]) < max_high_early and max(r_highs[5:12]) >= max_high_early * 0.999:
                sweep_score = 0.6
                ob_detail += " + SWEEP↓"
    
    combined = max(ob_score, sweep_score)
    elements.append({"name": "OB/SWEEP", "met": combined > 0.25,
                     "weight": 0.15, "weighted": combined * 0.15,
                     "detail": ob_detail, "raw_score": combined})
    
    # ═══════════════════════════════════════════════════════════
    #  ELEMENT 5: KILL ZONE (0.10)
    # ═══════════════════════════════════════════════════════════
    kz_score = 0
    kz_detail = "Unknown"
    if current_ts_ms:
        sess = classify_session(current_ts_ms)
        if sess["is_executable_window"]:
            kz_score = 1.0
            kz_detail = f"✅ {sess['session']}"
            if sess.get("in_silver_bullet"):
                kz_detail += " + SB"
        else:
            kz_score = 0
            kz_detail = f"❌ {sess['session']}"
    
    elements.append({"name": "KILL_ZONE", "met": kz_score > 0.5,
                     "weight": 0.10, "weighted": kz_score * 0.10,
                     "detail": kz_detail, "raw_score": kz_score})
    
    # ═══════════════════════════════════════════════════════════
    #  ELEMENT 6: PD ARRAY (0.05)
    # ═══════════════════════════════════════════════════════════
    pd_score = 0
    pd_detail = "N/A"
    if n > 30:
        sh = max(entry_data["highs"][-30:])
        sl2 = min(entry_data["lows"][-30:])
        if sh > sl2:
            pd = compute_premium_discount(sl2, sh, current_price, is_bullish_setup=is_long)
            zone = pd.get("zone", "?")
            in_ote = pd.get("in_ote_zone", False)
            if is_long and zone == "DISCOUNT":
                pd_score = 1.0 if in_ote else 0.8
            elif not is_long and zone == "PREMIUM":
                pd_score = 1.0 if in_ote else 0.8
            elif zone == "AT_EQUILIBRIUM":
                pd_score = 0.4
            pd_detail = f"{zone}{' (OTE!)' if in_ote else ''}"
    
    elements.append({"name": "PD_ARRAY", "met": pd_score > 0.3,
                     "weight": 0.05, "weighted": pd_score * 0.05,
                     "detail": pd_detail, "raw_score": pd_score})
    
    # ═══════════════════════════════════════════════════════════
    #  CONFLUENCE SCORE
    # ═══════════════════════════════════════════════════════════
    total_score = sum(e["weighted"] for e in elements)
    met_count = sum(1 for e in elements if e["met"])
    status = "READY" if total_score >= 0.60 else ("PENDING" if total_score >= 0.45 else "NO_TRADE")
    
    # ═══════════════════════════════════════════════════════════
    #  BUILD PLAN — FIX 3 & 4: ENTRY AT PD ARRAY ONLY
    # ═══════════════════════════════════════════════════════════
    # v1 كان: entry = current_price (market entry!) لو PD Array بعيد
    # v2: entry = PD Array (FVG CE أو OB mid) — ما في market entry أبداً
    # FIX 4: لو ما في PD Array قريب (0.5%) → NO TRADE فوراً
    plan = None
    entry_price = None
    entry_source = None
    
    if status in ("READY", "PENDING"):
        # Find nearest PD Array within 0.5% of current price
        if agreeing_fvgs:
            nf = min(agreeing_fvgs, key=lambda f: abs(f.get("ce", 0) - current_price))
            fvg_dist_pct = abs(nf["ce"] - current_price) / current_price * 100
            if fvg_dist_pct <= 0.5:
                entry_price = nf["ce"]
                entry_source = f"FVG@{nf['index_from_end']}"
        
        if entry_price is None and agreeing_obs:
            no = min(agreeing_obs,
                    key=lambda o: abs((o["top"] + o["bottom"]) / 2 - current_price))
            mid = (no["top"] + no["bottom"]) / 2
            ob_dist_pct = abs(mid - current_price) / current_price * 100
            if ob_dist_pct <= 0.5:
                entry_price = mid
                entry_source = f"OB@{no['index_from_end']}"
        
        # FIX 4: No PD Array nearby = NO TRADE
        if entry_price is None:
            status = "NO_TRADE"
        else:
            # Build plan
            # SL
            sl_anchors = find_structural_sl_anchors(entry_data, is_long=is_long,
                                                     reference_price=entry_price)
            anchors = sl_anchors.get("anchors", [])
            
            highs_arr = np.array(entry_data.get("highs", []))
            lows_arr = np.array(entry_data.get("lows", []))
            closes_arr = np.array(entry_data.get("closes", []))
            atr_val = entry_price * 0.003
            if len(closes_arr) > 14:
                tr = np.maximum(highs_arr[1:] - lows_arr[1:],
                    np.maximum(np.abs(highs_arr[1:] - closes_arr[:-1]),
                               np.abs(lows_arr[1:] - closes_arr[:-1])))
                atr_val = np.mean(tr[-14:]) if len(tr) >= 14 else np.mean(tr)
            buffer = max(atr_val * 0.3, entry_price * 0.002)
            
            if anchors:
                sl_price = (anchors[0]["price"] - buffer if is_long
                           else anchors[0]["price"] + buffer)
            else:
                sl_price = (entry_price - max(atr_val * 2, entry_price * 0.004) if is_long
                           else entry_price + max(atr_val * 2, entry_price * 0.004))
            
            sl_dist = abs(entry_price - sl_price)
            min_sl = entry_price * 0.004
            if sl_dist < min_sl:
                sl_price = entry_price - min_sl if is_long else entry_price + min_sl
                sl_dist = min_sl
            
            # TP
            targets = find_tp_targets(entry_data, entry_price, sl_price,
                                       is_long=is_long, htf_data_sources=htf_data_sources)
            tp1 = targets.get("tp1")
            tp2 = targets.get("tp2")
            tp1_price = tp1.get("price") if isinstance(tp1, dict) else tp1
            if not tp1_price:
                tp1_price = entry_price + sl_dist * 2 if is_long else entry_price - sl_dist * 2
            rr = abs(tp1_price - entry_price) / sl_dist if sl_dist > 0 else 0
            
            plan = {
                "direction": "BUY_LIMIT" if is_long else "SELL_LIMIT",
                "entry": round(entry_price, 2),
                "stop_loss": round(sl_price, 2),
                "tp": round(tp1_price, 2),
                "tp1": tp1 if isinstance(tp1, dict) else {"price": round(tp1_price, 2)},
                "tp2": tp2,
                "rr": round(rr, 2),
                "basis": f"Confluence {total_score:.2f} via {entry_source}",
            }
    
    # ═══════════════════════════════════════════════════════════
    #  NARRATIVE
    # ═══════════════════════════════════════════════════════════
    parts = [f"CONFLUENCE: {total_score:.2f} ({status}, {met_count} elements met)"]
    for e in elements:
        parts.append(f"  {'✅' if e['met'] else '❌'} {e['name']}: "
                    f"{e['raw_score']:.0%}×{e['weight']:.0%}={e['weighted']:.3f} — {e['detail']}")
    if entry_price is None and total_score >= 0.45:
        parts.append("  ❌ ENTRY_ZONE: No PD Array within 0.5% — NO TRADE")
    elif entry_price is not None:
        parts.append(f"  ✅ ENTRY_ZONE: {entry_source} "
                    f"({abs(entry_price - current_price) / current_price * 100:.2f}%)")
    if plan:
        parts.append(f"\n  PLAN: {plan['direction']} @{plan['entry']:,.0f} "
                    f"SL={plan['stop_loss']:,.0f} TP={plan['tp']:,.0f} R:R={plan['rr']}")
    
    return {"score": round(total_score, 3), "status": status, "elements": elements,
            "plan": plan, "narrative": "\n".join(parts), "met_count": met_count}
