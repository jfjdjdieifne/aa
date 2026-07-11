# -*- coding: utf-8 -*-
"""ict_daily_context.py v2 — Session Bias حسب مايكل."""
import numpy as np, datetime
from zoneinfo import ZoneInfo
NY_TZ=ZoneInfo("America/New_York"); UTC_TZ=ZoneInfo("UTC")

def compute_previous_day_levels(daily_data, current_ts_ms=None):
    if not daily_data or not daily_data.get("closes"): return {"found":False}
    closes,highs,lows,opens=daily_data["closes"],daily_data["highs"],daily_data["lows"],daily_data["opens"]
    n=len(closes)
    if n<2: return {"found":False}
    prev_idx=-2
    if current_ts_ms and daily_data.get("timestamps"):
        dt_ny=datetime.datetime.fromtimestamp(current_ts_ms/1000,tz=UTC_TZ).astimezone(NY_TZ)
        today_ms=int(dt_ny.replace(hour=0,minute=0,second=0,microsecond=0).timestamp()*1000)
        prev=[i for i,ts in enumerate(daily_data["timestamps"]) if ts<today_ms]
        if prev: prev_idx=prev[-1]
    pdh,pdl,pdo,pdc=float(highs[prev_idx]),float(lows[prev_idx]),float(opens[prev_idx]),float(closes[prev_idx])
    mid=(pdh+pdl)/2; rng=pdh-pdl
    cd=(pdc-mid)/rng if rng>0 else 0
    carry="BULLISH" if cd>0.05 else("BEARISH" if cd<-0.05 else "NEUTRAL")
    cs=round(min(abs(cd)*2,1.0),3)
    pb=pdc-pdo; pbp=pb/pdo*100 if pdo>0 else 0
    pcd="BULLISH" if pb>0 else "BEARISH"
    lp=float(closes[-1])
    pp="ABOVE_RANGE" if lp>pdh else("BELOW_RANGE" if lp<pdl else "INSIDE_RANGE")
    return {"pdh":pdh,"pdl":pdl,"pdo":pdo,"pdc":pdc,"midpoint":round(mid,6),"range_size":round(rng,6),
            "carry":carry,"carry_strength":cs,"carry_distance_raw":round(cd,4),
            "current_vs_pdh_pct":round((lp-pdh)/pdh*100,4) if pdh>0 else 0,
            "current_vs_pdl_pct":round((lp-pdl)/pdl*100,4) if pdl>0 else 0,
            "current_price":lp,"price_position":pp,
            "prev_day_body_pct":round(pbp,3),"prev_candle_dir":pcd,"prev_day_index":prev_idx,"found":True}

def _compute_recent_order_flow(daily_data, lookback=5):
    if not daily_data or daily_data.get("count",0)<lookback+2: return {"direction":"NEUTRAL","confidence":0.0,"detail":"insufficient"}
    hi,lo,cl,op=daily_data["highs"][-lookback-1:],daily_data["lows"][-lookback-1:],daily_data["closes"][-lookback-1:],daily_data["opens"][-lookback-1:]
    n=len(hi); hh=hl=lh=ll=0
    for i in range(1,n):
        if hi[i]>hi[i-1]: hh+=1
        elif hi[i]<hi[i-1]: lh+=1
        if lo[i]>lo[i-1]: hl+=1
        elif lo[i]<lo[i-1]: ll+=1
    bs=hh+hl; ss=lh+ll; tot=bs+ss
    if tot==0: return {"direction":"NEUTRAL","confidence":0.0,"detail":"no changes"}
    br=bs/tot; sr=ss/tot
    lb=[cl[i]-op[i] for i in range(max(0,n-3),n)]
    bb=sum(1 for b in lb if b>0); sb=sum(1 for b in lb if b<0)
    if br>0.6 and bb>=2: d,c="BULLISH",min(br*0.7+(bb/len(lb))*0.3,0.9)
    elif sr>0.6 and sb>=2: d,c="BEARISH",min(sr*0.7+(sb/len(lb))*0.3,0.9)
    elif br>0.55: d,c="BULLISH",br*0.5+0.1
    elif sr>0.55: d,c="BEARISH",sr*0.5+0.1
    else: d,c="NEUTRAL",0.0
    return {"direction":d,"confidence":round(c,3),"detail":f"last{lookback}:HH={hh} HL={hl} LH={lh} LL={ll} bodies={bb}B/{sb}S"}

def compute_unified_daily_bias(daily_data, mechanical_bias_anchor=None, fvgs_info=None, eqh_eql_info=None, previous_day_levels=None, current_price=None):
    if current_price is None and daily_data and daily_data.get("closes"): current_price=float(daily_data["closes"][-1])
    votes=[]; bw={"ORDER_FLOW":0.25,"DRAW_ON_LIQUIDITY":0.35,"IMBALANCE":0.20,"PREV_DAY_CARRY":0.20}
    rof=_compute_recent_order_flow(daily_data,lookback=5)
    votes.append({"source":"ORDER_FLOW","direction":rof["direction"],"confidence":rof["confidence"],"detail":rof["detail"]})
    dd,dc,ddet="NEUTRAL",0.0,"No pools"
    if eqh_eql_info and current_price:
        ue=[c for c in eqh_eql_info.get("eqh_clusters",[]) if c.get("status")=="UNSWEPT"]
        ul=[c for c in eqh_eql_info.get("eql_clusters",[]) if c.get("status")=="UNSWEPT"]
        ap=[]
        for c in ue:
            lv=c.get("level",0); t=c.get("touch_count",1); dp=abs(lv-current_price)/current_price if current_price>0 else 999
            ap.append(("BULLISH",t/max(dp,0.002),dp,lv,t,"EQH"))
        for c in ul:
            lv=c.get("level",0); t=c.get("touch_count",1); dp=abs(lv-current_price)/current_price if current_price>0 else 999
            ap.append(("BEARISH",t/max(dp,0.002),dp,lv,t,"EQL"))
        if previous_day_levels and previous_day_levels.get("found"):
            pdh2,pdl2=previous_day_levels["pdh"],previous_day_levels["pdl"]
            dh=abs(pdh2-current_price)/current_price if current_price>0 else 999
            dl=abs(pdl2-current_price)/current_price if current_price>0 else 999
            if pdh2>current_price: ap.append(("BULLISH",1/max(dh,0.002),dh,pdh2,1,"PDH"))
            if pdl2<current_price: ap.append(("BEARISH",1/max(dl,0.002),dl,pdl2,1,"PDL"))
        if ap:
            ap.sort(key=lambda x:-x[1]); b=ap[0]; dd=b[0]; dp=b[2]; t=b[4]
            tc=min(t*0.15,0.45); pc=max(0,0.45-dp*8); dc=min(tc+pc,0.9)
            ddet=f"{b[5]} {dd}@{b[3]:.0f} ({dp:.1f}%,{t}T)"
            if len(ap)>1 and ap[1][0]!=dd:
                if ap[1][1]/max(b[1],0.001)>0.7: dc*=0.6; ddet+=" [opposing]"
    votes.append({"source":"DRAW_ON_LIQUIDITY","direction":dd,"confidence":dc,"detail":ddet})
    id2,ic,idet="NEUTRAL",0.0,"No FVGs"
    if fvgs_info and current_price:
        bf=[f for f in fvgs_info.get("bullish_fvgs",[]) if f.get("filled_pct",100)<70]
        sf=[f for f in fvgs_info.get("bearish_fvgs",[]) if f.get("filled_pct",100)<70]
        def fs(f):
            ce=f.get("ce",current_price); d=abs(ce-current_price)/current_price if current_price>0 else 999
            return(100-f.get("filled_pct",100))/100/max(d,0.003)
        bb2=min(bf,key=lambda f:abs(f.get("ce",0)-current_price)) if bf else None
        sb2=min(sf,key=lambda f:abs(f.get("ce",0)-current_price)) if sf else None
        bs2=fs(bb2) if bb2 else 0; ss2=fs(sb2) if sb2 else 0
        if bb2 and sb2:
            if bs2>ss2*1.5: id2="BULLISH"; d=(bb2['ce']-current_price)/current_price*100; ic=min(0.3+(100-bb2.get('filled_pct',50))/200,0.75); idet=f"bull FVG@{bb2['ce']:.0f}({d:+.1f}%)"
            elif ss2>bs2*1.5: id2="BEARISH"; d=(sb2['ce']-current_price)/current_price*100; ic=min(0.3+(100-sb2.get('filled_pct',50))/200,0.75); idet=f"bear FVG@{sb2['ce']:.0f}({d:+.1f}%)"
            else: id2="NEUTRAL"; idet="balanced"
        elif bb2: id2="BULLISH"; d=(bb2['ce']-current_price)/current_price*100; ic=min(0.3+(100-bb2.get('filled_pct',50))/200,0.7); idet=f"bull FVG@{bb2['ce']:.0f}({d:+.1f}%)"
        elif sb2: id2="BEARISH"; d=(sb2['ce']-current_price)/current_price*100; ic=min(0.3+(100-sb2.get('filled_pct',50))/200,0.7); idet=f"bear FVG@{sb2['ce']:.0f}({d:+.1f}%)"
    votes.append({"source":"IMBALANCE","direction":id2,"confidence":ic,"detail":idet})
    pd,pdd,pdet="NEUTRAL",0.0,"No data"
    if previous_day_levels and previous_day_levels.get("found"):
        cr=previous_day_levels.get("carry","NEUTRAL"); cs2=previous_day_levels.get("carry_strength",0)
        pp=previous_day_levels.get("price_position","INSIDE"); pcd=previous_day_levels.get("prev_candle_dir","NEUTRAL")
        pbp=previous_day_levels.get("prev_body_pct",0)
        if cr==pcd and cr!="NEUTRAL": pd=cr; pdd=min(cs2*0.5+abs(pbp)/10,0.85); pdet=f"carry={cr}+candle={pcd} AGREE"
        elif cr!="NEUTRAL" and pcd!=cr: pd=pcd; pdd=abs(pbp)/15; pdet=f"carry={cr} vs candle={pcd} CONFLICT→momentum"
        elif pcd!="NEUTRAL": pd=pcd; pdd=abs(pbp)/12; pdet=f"candle {pcd} ({pbp:+.1f}%)"
        else: pd="NEUTRAL"; pdd=0; pdet=f"no signal, {pp}"
        if pp=="ABOVE_RANGE" and pd=="BULLISH": pdd=min(pdd*1.15,0.9)
        elif pp=="BELOW_RANGE" and pd=="BEARISH": pdd=min(pdd*1.15,0.9)
        elif pp=="ABOVE_RANGE" and pd=="BEARISH": pdd*=0.6; pdet+=" [conflict]"
        elif pp=="BELOW_RANGE" and pd=="BULLISH": pdd*=0.6; pdet+=" [conflict]"
    votes.append({"source":"PREV_DAY_CARRY","direction":pd,"confidence":pdd,"detail":pdet})
    aw={}; ta=0
    for v in votes:
        w=bw.get(v["source"],0.15)
        if v["direction"]!="NEUTRAL" and v["confidence"]>0.08: aw[v["source"]]=w; ta+=w
        else: aw[v["source"]]=0
    if ta==0: return {"bias":"UNCLEAR","strength":"WEAK","confidence":0,"votes":votes,"agreement_count":0,"total_sources":len(votes),"total_directional":0,"consensus_type":"INSUFFICIENT","narrative":"All NEUTRAL","recommendation":"SIT_OUT","weighted_score":0}
    for v in votes:
        nw=aw.get(v["source"],0)/ta; v["weight"]=round(nw,3)
        s=1 if v["direction"]=="BULLISH" else(-1 if v["direction"]=="BEARISH" else 0)
        v["weighted_vote"]=round(s*v["confidence"]*nw,4)
    ts=sum(v["weighted_vote"] for v in votes)
    bv=[v for v in votes if v["direction"]=="BULLISH" and v["confidence"]>0.08]
    sv=[v for v in votes if v["direction"]=="BEARISH" and v["confidence"]>0.08]
    ac=max(len(bv),len(sv)); ttd=len(bv)+len(sv); ab=abs(ts)
    if ab<0.12: bi,st,ct="UNCLEAR","WEAK","SPLIT"
    elif ts>0:
        bi="BULLISH"
        if ac>=3 and ab>0.25: st,ct="STRONG","FULL"
        elif ac>=2: st,ct="MODERATE","MAJORITY"
        else: st,ct="WEAK","MAJORITY"
    else:
        bi="BEARISH"
        if ac>=3 and ab>0.25: st,ct="STRONG","FULL"
        elif ac>=2: st,ct="MODERATE","MAJORITY"
        else: st,ct="WEAK","MAJORITY"
    conf=round(min(ab*150,95),1)
    rec="TRADE" if st in("STRONG","MODERATE") and ct in("FULL","MAJORITY") else("CAUTION" if st=="WEAK" and bi!="UNCLEAR" else "SIT_OUT")
    return {"bias":bi,"strength":st,"confidence":conf,"votes":votes,"agreement_count":ac,"total_sources":len(votes),"total_directional":ttd,"consensus_type":ct,"narrative":f"{bi}({st},{conf}%)[{ct}]","recommendation":rec,"weighted_score":round(ts,4)}
