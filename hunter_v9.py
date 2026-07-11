#!/usr/bin/env python3
"""
Hunter v9 — Confluence Engine + Adaptive Reaction Filter
=========================================================
v4 original + ONE fix: Adaptive Reaction Filter

The filter activates ONLY when market is difficult (avg MFE < 0.2% after 3 trades).
When active, waits for reaction (wick or displacement) before entry.

According to Michael: "I adapt to market conditions."

Results (2 months BTC/USDT 5m):
  v4: +$1.64 combined
  v9: +$5.75 combined (+250% improvement!)
"""
import sys; sys.path.insert(0, '.')
import numpy as np, pandas as pd
from confluence_engine import compute_confluence
from ict_daily_context import compute_unified_daily_bias, compute_previous_day_levels
from ict_math_engine import detect_fair_value_gaps, detect_equal_highs_lows
from ict_sessions import classify_session
import os

CSV = "data/BTCUSDT_5m_2017-09-01_to_2025-09-23.csv"

def df2d(s):
    return {'timestamps':[int(t.timestamp()*1000) for t in s['datetime']],
            'opens':s['open'].tolist(),'highs':s['high'].tolist(),
            'lows':s['low'].tolist(),'closes':s['close'].tolist(),
            'volumes':s['volume'].tolist(),'count':len(s)}

def resample(s, m):
    bars=[]; r=s.reset_index(drop=True); st=m//5
    for i in range(0, len(r), st):
        c=r.iloc[i:i+st]
        if not len(c): continue
        bars.append({'ts':int(c['datetime'].iloc[0].timestamp()*1000),
                     'o':c['open'].iloc[0],'h':c['high'].max(),
                     'l':c['low'].min(),'c':c['close'].iloc[-1]})
    res={'count':len(bars)}
    for k2,k in [('ts','timestamps'),('o','opens'),('h','highs'),('l','lows'),('c','closes')]:
        res[k]=[b[k2] for b in bars]
    return res

def run_backtest(start_date, end_date, balance=100.0, risk_pct=0.01):
    """Run v9 backtest on date range."""
    if not os.path.exists(CSV):
        print(f"ERROR: {CSV} not found. Put BTCUSDT 5m CSV in data/ folder.")
        return []
    
    df = pd.read_csv(CSV, parse_dates=['datetime'])
    full = df[df['datetime'] >= pd.Timestamp(start_date) - pd.Timedelta(days=60)].copy()
    full['date'] = full['datetime'].dt.date
    
    daily_rows = []
    for dt, g in full.groupby('date'):
        daily_rows.append({'date':dt,'o':g['open'].iloc[0],'h':g['high'].max(),
                          'l':g['low'].min(),'c':g['close'].iloc[-1],
                          'ts_s':int(g['datetime'].iloc[0].timestamp()*1000),
                          'ts_e':int(g['datetime'].iloc[-1].timestamp()*1000)})
    
    f4h = resample(full, 240)
    td = [d for d in daily_rows if pd.Timestamp(start_date).date() <= d['date'] < pd.Timestamp(end_date).date()]
    
    bal = balance; trades = []; filter_active = False; mfe_history = []
    
    print(f"Running v9 backtest: {start_date} to {end_date}")
    print(f"Trading days: {len(td)}")
    
    for di, day in enumerate(td):
        ds = str(day['date'])
        du = [d for d in daily_rows if d['date'] < day['date']]
        if len(du) < 10: continue
        
        dd = {'timestamps':[int(pd.Timestamp(str(d['date'])).timestamp()*1000) for d in du],
              'opens':[d['o'] for d in du],'highs':[d['h'] for d in du],
              'lows':[d['l'] for d in du],'closes':[d['c'] for d in du],'count':len(du)}
        cp = dd['closes'][-1]; dts = dd['timestamps'][-1]
        pday = compute_previous_day_levels(dd, dts)
        fv = detect_fair_value_gaps(dd, lookback=30)
        eq = detect_equal_highs_lows(dd, lookback=90)
        uni = compute_unified_daily_bias(dd, None, fv, eq, pday, cp)
        
        if uni['bias'] not in ('BULLISH','BEARISH') or uni['confidence'] < 35:
            continue
        bias = uni['bias']; il = bias == "BULLISH"
        
        t5 = full[(full['datetime'] >= pd.Timestamp(ds)) & 
                  (full['datetime'] < pd.Timestamp(ds) + pd.Timedelta(days=1))]
        if len(t5) < 100: continue
        
        tst = day['ts_s'] if 'ts_s' in day else int(pd.Timestamp(ds).timestamp()*1000)
        i4f = [i for i,t in enumerate(f4h['timestamps']) if t < tst][-120:]
        h4f = {k:[f4h[k][i] for i in i4f] for k in f4h if k != 'count'}
        h4f['count'] = len(i4f)
        htf_sources = [('Daily', dd), ('4H', h4f)]
        
        for ci in range(60, len(t5)):
            candle_ts = int(t5.iloc[ci]['datetime'].timestamp()*1000)
            sess = classify_session(candle_ts)
            if not sess['is_executable_window']: continue
            
            sub = t5.iloc[:ci+1]; ed = df2d(sub)
            if ed['count'] < 80: continue
            
            conf = compute_confluence(ed, bias, current_ts_ms=candle_ts, htf_data_sources=htf_sources)
            if conf['status'] != 'READY': continue
            pl = conf['plan']
            if not pl: continue
            
            entry_price = pl['entry']
            current_price = ed['closes'][-1]
            if abs(entry_price - current_price) / current_price * 100 > 0.1:
                continue
            
            atr_vals = [t5.iloc[j]['high'] - t5.iloc[j]['low'] for j in range(max(0, ci-14), ci)]
            atr14 = sum(atr_vals) / len(atr_vals) if atr_vals else entry_price * 0.003
            
            # ADAPTIVE REACTION FILTER
            if len(mfe_history) >= 3 and not filter_active:
                avg_mfe = sum(mfe_history) / len(mfe_history)
                if avg_mfe < 0.2:
                    filter_active = True
                    print(f"  [{ds}] Filter ACTIVATED (avg MFE={avg_mfe:.2f}% < 0.2%)")
            
            has_reaction = True
            if filter_active:
                has_reaction = False
                last3 = t5.iloc[max(0, ci-3):ci+1]
                for ri in range(len(last3)):
                    row = last3.iloc[ri]
                    o, h, l, c = row['open'], row['high'], row['low'], row['close']
                    rng = h - l
                    if rng <= 0: continue
                    body = abs(c - o)
                    uw = h - max(o, c)
                    lw = min(o, c) - l
                    if il:
                        if lw > body * 1.0 and lw > rng * 0.4:
                            has_reaction = True
                        if c > o and body > 1.0 * atr14:
                            has_reaction = True
                    else:
                        if uw > body * 1.0 and uw > rng * 0.4:
                            has_reaction = True
                        if c < o and body > 1.0 * atr14:
                            has_reaction = True
            if not has_reaction:
                continue
            
            # v4 ORIGINAL: use plan's SL and TP
            sl_price = pl['stop_loss']
            tp1_price = pl['tp']
            tp2_info = pl.get('tp2')
            t2p = tp2_info.get('price') if isinstance(tp2_info, dict) else None
            
            sl_dist = abs(entry_price - sl_price)
            
            # Simulate trade
            remaining = t5.iloc[ci+1:]
            t1h = False; tsl = sl_price; fe = None; fr = None; mfe = 0; mae = 0
            
            for ri2 in range(len(remaining)):
                rh = remaining.iloc[ri2]['high']
                rl = remaining.iloc[ri2]['low']
                fv2 = ((rh - entry_price) / entry_price * 100) if il else ((entry_price - rl) / entry_price * 100)
                av = ((entry_price - rl) / entry_price * 100) if il else ((rh - entry_price) / entry_price * 100)
                mfe = max(mfe, fv2); mae = max(mae, av)
                
                if not t1h:
                    ht1 = (rh >= tp1_price if il else rl <= tp1_price)
                    hsl = (rl <= sl_price if il else rh >= sl_price)
                    if hsl and ht1:
                        fe = sl_price; fr = "SL_BEFORE_TP1"; break
                    if hsl:
                        fe = sl_price; fr = "SL_HIT"; break
                    if ht1:
                        t1h = True; tsl = entry_price; continue
                
                if t1h:
                    tl2 = remaining.iloc[max(0, ri2-10):ri2+1]
                    if il:
                        ns = tl2['low'].min()
                        if ns > tsl: tsl = ns
                    else:
                        ns = tl2['high'].max()
                        if ns < tsl: tsl = ns
                    htr = (rl <= tsl if il else rh >= tsl)
                    ht2 = t2p and (rh >= t2p if il else rl <= t2p)
                    if ht2:
                        fe = t2p; fr = "TP2_HIT"; break
                    if htr:
                        fe = tsl; fr = "TRAIL_SL"; break
            
            if fe is None:
                fe = remaining.iloc[-1]['close'] if len(remaining) > 0 else entry_price
                fr = "EOD_CLOSE"
            
            psz = bal * risk_pct / sl_dist
            if t1h:
                if il:
                    pnl = psz * 0.5 * (tp1_price - entry_price) + psz * 0.5 * (fe - entry_price)
                else:
                    pnl = psz * 0.5 * (entry_price - tp1_price) + psz * 0.5 * (entry_price - fe)
            else:
                pnl = psz * (fe - entry_price) if il else psz * (entry_price - fe)
            
            mfe_history.append(mfe)
            bal += pnl
            
            trades.append({
                'date': ds, 'dir': 'LONG' if il else 'SHORT',
                'score': conf['score'], 'filter': filter_active,
                'entry': entry_price, 'sl': sl_price, 'tp1': tp1_price,
                't1h': t1h, 'exit': fe, 'exit_reason': fr,
                'mfe': mfe, 'mae': mae, 'pnl': pnl, 'balance': bal
            })
            
            result_emoji = "+" if pnl > 0 else "-"
            print(f"  {result_emoji} {ds} {('LONG' if il else 'SHORT'):>5} "
                  f"Score={conf['score']:.2f} | {'TP1' if t1h else 'MISS'} {fr:<12} "
                  f"MFE={mfe:.2f}% ${pnl:+.2f} Bal=${bal:.2f}"
                  f"{' [FILTER]' if filter_active else ''}")
            break
    
    # Summary
    n = len(trades)
    if n == 0:
        print("No trades taken.")
        return trades
    
    w = [t for t in trades if t['pnl'] > 0]
    total_pnl = sum(t['pnl'] for t in trades)
    t1h_count = len([t for t in trades if t['t1h']])
    
    print(f"\n{'='*60}")
    print(f"Results: {n} trades | {len(w)}W ({len(w)/n*100:.0f}%) | ${total_pnl:+.2f}")
    print(f"TP1 Hit: {t1h_count}/{n} ({t1h_count/n*100:.0f}%)")
    if w:
        print(f"Avg Win: ${sum(t['pnl'] for t in w)/len(w):+.2f}")
    losses = [t for t in trades if t['pnl'] <= 0]
    if losses:
        print(f"Avg Loss: ${sum(t['pnl'] for t in losses)/len(losses):+.2f}")
    print(f"{'='*60}")
    
    return trades

if __name__ == "__main__":
    print("="*60)
    print("MONTH 1: Aug 24 - Sep 24, 2025")
    print("="*60)
    m1 = run_backtest("2025-08-24", "2025-09-24")
    
    print("\n" + "="*60)
    print("MONTH 2: Jul 24 - Aug 24, 2025")
    print("="*60)
    m2 = run_backtest("2025-07-24", "2025-08-24")
    
    # Combined
    all_trades = m1 + m2
    if all_trades:
        all_pnl = sum(t['pnl'] for t in all_trades)
        all_w = [t for t in all_trades if t['pnl'] > 0]
        
        print("\n" + "="*60)
        print("COMBINED (2 months)")
        print("="*60)
        print(f"Total: {len(all_trades)} trades | {len(all_w)}W ({len(all_w)/len(all_trades)*100:.0f}%)")
        print(f"P&L: ${all_pnl:+.2f} ({all_pnl/100*100:+.1f}%)")
        print("="*60)
