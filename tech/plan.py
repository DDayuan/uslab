"""USD allocation simulator. Account value includes USD cash, costs, and any stocks."""
import math
from datetime import date
from sessions import review_dates,next_session
from tech.market import UNIVERSE
from tech.strategy import MODES,FEE,budget_ratio,EARLIEST


def windows(day,request,phase):
    funding=date.fromisoformat(request.get("funding") or EARLIEST).isoformat()
    if funding<EARLIEST:raise ValueError("首次到账时间不得早于 2026-12-31")
    reviews=review_dates(funding,3)
    if len(reviews)!=3:raise ValueError("交易日历覆盖不足，无法生成三期计划")
    # Missed windows move forward. Never treat a past review as a pending order.
    if day>reviews[phase-1]:
        reviews[phase-1:]=review_dates(day,4-phase)
    if len(reviews)!=3:raise ValueError("交易日历覆盖不足，无法复核")
    schedule=[dict(review=d,trade=next_session(d)) for d in reviews]
    ready=request.get("funded") is True and day==reviews[phase-1]
    return schedule,ready


def amount(v):
    x=float(v)
    if not math.isfinite(x) or x<0 or x>1e10:raise ValueError("请填写有效的非负金额")
    return x


def cents(x):
    return math.floor(x*100+1e-6)/100


def size(report,request):
    nav=amount(request.get("nav",cents(100000/report["fx"]["rate"])))
    peak=amount(request.get("peak",nav))
    reserve=amount(request.get("protected",0))
    if not nav or not peak or peak<nav or reserve>nav:
        raise ValueError("账户净值须为正，历史峰值不得低于净值，预留资金不得超过净值。")
    held=request.get("held",{})
    if not isinstance(held,dict) or set(held)-set(UNIVERSE):
        raise ValueError("只模拟独立的科技股账户")
    owned={t:amount(held.get(t,0)) for t in UNIVERSE}
    invested=sum(owned.values())
    if invested>nav:raise ValueError("持仓市值不能超过账户净值")
    mode=request.get("mode","reserve")
    style=request.get("style","focus")
    if style not in ("focus","weight"):raise ValueError("组合方案无效")
    phase=int(request.get("phase",1))
    if phase not in (1,2,3) or mode not in MODES:raise ValueError("不支持的情景")
    schedule,ready=windows(report["date"],request,phase)
    dd=1-nav/peak
    eq=min(nav-reserve,nav*budget_ratio(dd,MODES[mode]))
    batch=(.5,.75,1.)[phase-1]
    totals={}
    for t in UNIVERSE:
        totals[t]=cents(report["assets"][t][style]*eq)
    full=round(sum(totals.values()),2)
    active=min(full*batch,nav-reserve)
    trims=[t for t in UNIVERSE if owned[t]>totals[t]+.01]
    notes=[]
    if dd>=.18-1e-12:notes.append("从峰值回撤达到 18%，暂停新增，复核退出。")
    if trims:notes.append("超出目标，先复核减仓再新增："+"、".join(trims))
    room=0 if notes else max(0,active-invested)
    deficits={t:max(0,totals[t]*batch-owned[t]) for t in UNIVERSE}
    factor=min(1.,room/max(1e-8,sum(deficits.values())))
    lines={}
    for t,v in totals.items():
        buy=cents(deficits[t]*factor)
        cost=report["assets"][t]["close"]*(1+FEE)
        lines[t]=dict(target=v,owned=owned[t],buy=buy,whole=math.floor(buy/cost),
                      fullWhole=math.floor(v/cost),trim=cents(max(0,owned[t]-v)))
    added=round(sum(x["buy"] for x in lines.values()),2)
    return dict(nav=nav,peak=peak,dd=dd,mode=mode,phase=phase,target=full,cash=round(nav-full,2),
                style=style,schedule=schedule,ready=ready,availableNow=added if ready else 0,
                buy=added,lines=lines,notes=notes,remaining=round(nav-invested-added,2),
                shocks=[{"loss":s,"dd":1-(nav-s*full)/peak,"lossUsd":round(s*full,2)} for s in (.30,.50,.60,.70,1.)])
