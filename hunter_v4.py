#!/usr/bin/env python3
"""TRADE HUNTER v4 — Confluence v2 (ALL 4 FIXES)."""
import sys; sys.path.insert(0, '.')
import numpy as np, pandas as pd
from ict_daily_context import *
from ict_math_engine import *
from confluence_engine import compute_confluence
from ict_sessions import classify_session

CSV="/home/user/aa/extracted/bot2/BTCUSDT_5m_2017-09-01_to_2025-09-23.csv"
df=pd.read_csv(CSV,parse_dates=['datetime'])
full=df[df['datetime']>='2025-07-01'].copy()
cutoff=pd.Timestamp('2025-08-24')
full['date']=full['datetime'].dt.date
daily_rows=[]
for dt,g in full.groupby('date'):
    daily_rows.append({'date':dt,'o':g['open'].iloc[0],'h':g['high'].max(),'l':g['low'].min(),'c':g['close'].iloc[-1],
                       'ts_s':int(g['datetime'].iloc[0].timestamp()*1000),'ts_e':int(g['datetime'].iloc[-1].timestamp()*1000)})
def df2d(s):
    return {'timestamps':[int(t.timestamp()*1000) for t in s['datetime']],'opens':s['open'].tolist(),'highs':s['high'].tolist(),
            'lows':s['low'].tolist(),'closes':s['close'].tolist(),'volumes':s['volume'].tolist(),'count':len(s)}
def resample(s,m):
    bars=[]; r=s.reset_index(drop=True); st=m//5
    for i in range(0,len(r),st):
        c=r.iloc[i:i+st]
        if not len(c): continue
        bars.append({'ts':int(c['datetime'].iloc[0].timestamp()*1000),'o':c['open'].iloc[0],'h':c['high'].max(),'l':c['low'].min(),'c':c['close'].iloc[-1]})
    res={'count':len(bars)}
    for k2,k in [('ts','timestamps'),('o','opens'),('h','highs'),('l','lows'),('c','closes')]:
        res[k]=[b[k2] for b in bars]
    return res

f4h=resample(full,240)
td=[d for d in daily_rows if d['date']>=cutoff.date()]
MIN_BIAS_CONF=35; BAL=100.0; RSK=0.01; bal=BAL; trades=[]; daily_debug=[]

def simulate_trade(t5, ci, entry_price, sl_price, t1p, t2p, is_long, bal):
    """Simulate from entry to EOD. Returns trade result dict."""
    sl_dist=abs(entry_price-sl_price)
    psz=bal*RSK/sl_dist if sl_dist>0 else 0
    pv=psz*entry_price
    remaining=t5.iloc[ci+1:]
    t1h=False; tsl=sl_price; fe=None; fr=None; mfe=0; mae=0
    for ri in range(len(remaining)):
        rh=remaining.iloc[ri]['high']; rl=remaining.iloc[ri]['low']
        fv2=((rh-entry_price)/entry_price*100) if is_long else ((entry_price-rl)/entry_price*100)
        av=((entry_price-rl)/entry_price*100) if is_long else ((rh-entry_price)/entry_price*100)
        mfe=max(mfe,fv2); mae=max(mae,av)
        if not t1h:
            ht1=(rh>=t1p if is_long else rl<=t1p); hsl=(rl<=sl_price if is_long else rh>=sl_price)
            if hsl and ht1: fe=sl_price; fr="SL_BEFORE_TP1"; break
            if hsl: fe=sl_price; fr="SL_HIT"; break
            if ht1: t1h=True; tsl=entry_price; continue
        if t1h:
            tl=remaining.iloc[max(0,ri-10):ri+1]
            if is_long:
                ns=tl['low'].min()
                if ns>tsl: tsl=ns
            else:
                ns=tl['high'].max()
                if ns<tsl: tsl=ns
            htr=(rl<=tsl if is_long else rh>=tsl)
            ht2=t2p and (rh>=t2p if is_long else rl<=t2p)
            if ht2: fe=t2p; fr="TP2_HIT"; break
            if htr: fe=tsl; fr="TRAIL_SL"; break
    if fe is None:
        fe=remaining.iloc[-1]['close'] if len(remaining)>0 else entry_price; fr="EOD_CLOSE"
    if t1h:
        if is_long: pnl=psz*0.5*(t1p-entry_price)+psz*0.5*(fe-entry_price)
        else: pnl=psz*0.5*(entry_price-t1p)+psz*0.5*(entry_price-fe)
    else:
        pnl=psz*(fe-entry_price) if is_long else psz*(entry_price-fe)
    rr=abs(fe-entry_price)/sl_dist if sl_dist>0 else 0
    return {'t1h':t1h,'fe':fe,'fr':fr,'mfe':mfe,'mae':mae,'psz':psz,'pv':pv,'pnl':pnl,'rr':rr,
            'sl_pct':sl_dist/entry_price*100}

for di, day in enumerate(td):
    ds=str(day['date'])
    du=[d for d in daily_rows if d['date']<day['date']]
    if len(du)<10: continue
    dd={'timestamps':[int(pd.Timestamp(str(d['date'])).timestamp()*1000) for d in du],
        'opens':[d['o'] for d in du],'highs':[d['h'] for d in du],
        'lows':[d['l'] for d in du],'closes':[d['c'] for d in du],'count':len(du)}
    cp=dd['closes'][-1]; dts=dd['timestamps'][-1]
    pday=compute_previous_day_levels(dd,dts)
    fv=detect_fair_value_gaps(dd,lookback=30); eq=detect_equal_highs_lows(dd,lookback=90)
    uni=compute_unified_daily_bias(dd,None,fv,eq,pday,cp)
    if uni['bias'] not in('BULLISH','BEARISH') or uni['confidence']<MIN_BIAS_CONF:
        daily_debug.append({'date':ds,'bias':uni['bias'],'conf':uni['confidence'],'action':'SKIP_BIAS','score':0}); continue
    bias=uni['bias']; il=bias=="BULLISH"
    t5=full[(full['datetime']>=pd.Timestamp(ds))&(full['datetime']<pd.Timestamp(ds)+pd.Timedelta(days=1))]
    if len(t5)<100:
        daily_debug.append({'date':ds,'bias':bias,'conf':uni['confidence'],'action':'SKIP_DATA','score':0}); continue
    tst=day['ts_s'] if 'ts_s' in day else int(pd.Timestamp(ds).timestamp()*1000)
    i4=[i for i,t in enumerate(f4h['timestamps']) if t<tst][-120:]
    h4={k:[f4h[k][i] for i in i4] for k in f4h if k!='count'}; h4['count']=len(i4)
    htf_sources=[('Daily',dd),('4H',h4)]
    traded_today=False; best_score=0; best_time=""; best_status=""; kz_scans=0
    pending_limit=None

    for ci in range(60, len(t5)):
        candle_ts=int(t5.iloc[ci]['datetime'].timestamp()*1000)
        sess=classify_session(candle_ts)
        
        # Check pending limit fill
        if pending_limit and not traded_today:
            ep=pending_limit['entry']; row_h=t5.iloc[ci]['high']; row_l=t5.iloc[ci]['low']
            if (il and row_l<=ep) or (not il and row_h>=ep):
                traded_today=True
                sim=simulate_trade(t5,ci,ep,pending_limit['sl'],pending_limit['tp1'],pending_limit.get('tp2'),il,bal)
                pp=sim['pnl']/bal*100; bal+=sim['pnl']
                ny_time=pending_limit['time']
                fill_time=pd.Timestamp(candle_ts,unit='ms',tz='UTC').tz_convert('America/New_York').strftime('%H:%M')
                trades.append({
                    'date':ds,'time':ny_time,'fill_time':fill_time,'sess':pending_limit['sess'],
                    'score':pending_limit['score'],'bias':bias,'dir':'LONG' if il else 'SHORT',
                    'entry':ep,'sl':pending_limit['sl'],'tp1':pending_limit['tp1'],'tp2':pending_limit.get('tp2'),
                    't1h':sim['t1h'],'fe':sim['fe'],'fr':sim['fr'],'mfe':sim['mfe'],'mae':sim['mae'],
                    'psz':sim['psz'],'pv':sim['pv'],'pnl':sim['pnl'],'pp':pp,'rr':sim['rr'],'bal':bal,
                    'sl_pct':sim['sl_pct'],'out':'WIN' if sim['pnl']>0 else 'LOSS',
                    'us':uni['strength'],'uc':uni['confidence']})
                break
        
        if not sess['is_executable_window'] and sess['session'] not in ('PRE_NY',): continue
        kz_scans+=1
        sub=t5.iloc[:ci+1]; ed=df2d(sub)
        if ed['count']<80: continue
        conf=compute_confluence(ed,bias,current_ts_ms=candle_ts,htf_data_sources=htf_sources)
        if conf['score']>best_score:
            best_score=conf['score']
            best_time=pd.Timestamp(candle_ts,unit='ms',tz='UTC').tz_convert('America/New_York').strftime('%H:%M')
            best_status=conf['status']
        if conf['status']!='READY' or traded_today: continue
        if not sess['is_executable_window']: continue
        pl=conf['plan']
        if not pl: continue
        entry_price=pl['entry']; current_price=ed['closes'][-1]
        entry_dist=abs(entry_price-current_price)/current_price*100
        if entry_dist<=0.1:
            traded_today=True
            t2p=pl.get('tp2',{}).get('price') if isinstance(pl.get('tp2'),dict) else None
            sim=simulate_trade(t5,ci,entry_price,pl['stop_loss'],pl['tp'],t2p,il,bal)
            pp=sim['pnl']/bal*100; bal+=sim['pnl']
            ny_time=pd.Timestamp(candle_ts,unit='ms',tz='UTC').tz_convert('America/New_York').strftime('%H:%M')
            trades.append({
                'date':ds,'time':ny_time,'fill_time':ny_time,'sess':sess['session'],
                'score':conf['score'],'bias':bias,'dir':'LONG' if il else 'SHORT',
                'entry':entry_price,'sl':pl['stop_loss'],'tp1':pl['tp'],'tp2':t2p,
                't1h':sim['t1h'],'fe':sim['fe'],'fr':sim['fr'],'mfe':sim['mfe'],'mae':sim['mae'],
                'psz':sim['psz'],'pv':sim['pv'],'pnl':sim['pnl'],'pp':pp,'rr':sim['rr'],'bal':bal,
                'sl_pct':sim['sl_pct'],'out':'WIN' if sim['pnl']>0 else 'LOSS',
                'us':uni['strength'],'uc':uni['confidence']})
            break
        elif pending_limit is None:
            ny_time=pd.Timestamp(candle_ts,unit='ms',tz='UTC').tz_convert('America/New_York').strftime('%H:%M')
            t2p=pl.get('tp2',{}).get('price') if isinstance(pl.get('tp2'),dict) else None
            pending_limit={'entry':entry_price,'sl':pl['stop_loss'],'tp1':pl['tp'],'tp2':t2p,
                          'time':ny_time,'sess':sess['session'],'score':conf['score']}
    
    daily_debug.append({'date':ds,'bias':bias,'conf':uni['confidence'],
                        'action':'TRADED' if traded_today else('LIMIT' if pending_limit else 'NO_SETUP'),
                        'score':best_score,'best_time':best_time,'best_status':best_status,'kz_scans':kz_scans})

# ═══ PRINT ═══
print("="*140)
print(f"  🎯 HUNTER v4 — Confluence v2 (ALL 4 FIXES)")
print(f"  FIX1:Disp=6bars | FIX2:MSS=10bars | FIX3:Entry=PD Array | FIX4:No PD=NO TRADE")
print("="*140)

n=len(trades)
if n>0:
    for i,t in enumerate(trades):
        e="🟢" if t['pnl']>0 else "🔴"
        t1s=f"${t['tp1']:,.0f}" if t['tp1'] else "—"
        print(f"\n{'━'*140}")
        print(f"  {e} #{i+1} | {t['date']} {t['time']}→fill@{t['fill_time']} | {t['sess']} | {t['dir']} | Score={t['score']:.2f} | {t['bias']}({t['us']},{t['uc']:.0f}%)")
        print(f"  📍 Entry=${t['entry']:,.2f} | 🛑 SL=${t['sl']:,.2f} ({t['sl_pct']:.2f}%) | 🎯 TP1={t1s}")
        t1t=f"✅ TP1→50%+BE" if t['t1h'] else "❌ TP1 missed"
        print(f"  📈 {t1t} | Exit=${t['fe']:,.2f}({t['fr']}) | MFE={t['mfe']:.2f}% MAE={t['mae']:.2f}% R:R={t['rr']:.2f}")
        pe="✅" if t['pnl']>0 else "❌"
        print(f"  💰 {t['psz']:.6f}BTC(${t['pv']:.0f}) | {pe} ${t['pnl']:+.2f}({t['pp']:+.2f}%) | Bal=${t['bal']:.2f}")
    
    w=[t for t in trades if t['pnl']>0]; l2=[t for t in trades if t['pnl']<=0]
    t1h2=[t for t in trades if t['t1h']]
    tp=sum(t['pnl'] for t in trades)
    pk=BAL; md=0
    for t in trades:
        if t['bal']>pk: pk=t['bal']
        d2=(pk-t['bal'])/pk*100
        if d2>md: md=d2
    
    print(f"\n{'='*140}")
    print(f"  📊 COMPARISON")
    print(f"{'='*140}")
    print(f"  {'Metric':<22} {'v1':>8} {'v2':>8} {'v3':>8} {'v4':>8}")
    print(f"  {'─'*55}")
    print(f"  {'Trades':<22} {'5':>8} {'1':>8} {'14':>8} {n:>8}")
    print(f"  {'Wins':<22} {'2':>8} {'0':>8} {'6':>8} {len(w):>8}")
    print(f"  {'Win Rate':<22} {'40%':>8} {'0%':>8} {'43%':>8} {f'{len(w)/n*100:.0f}%':>8}")
    print(f"  {'TP1 Hit':<22} {'0':>8} {'0':>8} {'5':>8} {len(t1h2):>8}")
    print(f"  {'P&L':<22} {'-$0.33':>8} {'-$1.00':>8} {'+$2.27':>8} {f'${tp:+.2f}':>8}")
    print(f"  {'Max DD':<22} {'2.0%':>8} {'1.0%':>8} {'3.0%':>8} {f'{md:.1f}%':>8}")
    if w: print(f"\n  Avg win: ${sum(t['pnl'] for t in w)/len(w):+.2f}")
    if l2: print(f"  Avg loss: ${sum(t['pnl'] for t in l2)/len(l2):+.2f}")
else:
    print(f"\n  ⚠️ ZERO TRADES")
    print(f"  v4 is the strictest — only trades when ALL conditions are fresh + PD Array entry")
    print(f"  This is EXPECTED for range-bound months. Michael: 'No setup = no trade.'")

limit_days=sum(1 for d in daily_debug if d['action']=='LIMIT')
print(f"\n  📅 Day summary: {len(td)} days | {sum(1 for d in daily_debug if d['action']=='TRADED')} traded | {limit_days} limit unfilled | {sum(1 for d in daily_debug if 'SKIP' in d['action'])} skipped bias | {sum(1 for d in daily_debug if d['action']=='NO_SETUP')} no setup")

print(f"\n  {'Date':<12} {'Bias':<8} {'Conf':>5} {'KZ':>4} {'Best':>6} {'Status':<12} {'Action'}")
print(f"  {'─'*70}")
for d in daily_debug:
    ac="🟢" if d['action']=='TRADED' else("📋" if d['action']=='LIMIT' else("⚪" if 'SKIP' in d['action'] else "🔍"))
    print(f"  {d['date']:<12} {d['bias']:<8} {d['conf']:>4.0f}% {d.get('kz_scans',0):>4} {d.get('score',0):>6.3f} {d.get('best_status',''):>12} {ac} {d['action']}")

print(f"\n{'='*140}")
