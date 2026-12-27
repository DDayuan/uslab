"""Monthly cross-sectional ranking, daily risk review, and independently evaluated ridge."""
from collections import Counter
import numpy as np
import pandas as pd
from audit import prices,fx_rates,require,dates
from feeds import read
from research import factors,fit
from sessions import calendar,month_ends,next_session,review_dates
from tech.facts import filings,asof,valuation
from tech.market import UNIVERSE, verify
from tech.value import enrich,panel

VERSION="tech-usd-2"
EARLIEST="2026-12-31"
FEE=.003
LIMIT=.20
MODES={"reserve":1.0,"stress":.60}
TICKERS=list(UNIVERSE)
COLS=["SPY",*TICKERS]


def market(folder):
    day=verify(folder)["session"]
    ix=calendar().sessions_in_range(pd.Timestamp(day).replace(day=1)-pd.DateOffset(months=117),day)
    require(str(ix[-1].date())==day,"交易日不正确")
    fx,ref=fx_rates(folder,ix)
    adj,stats,facts={},{},{}
    for t in COLS:
        try:
            p,s=prices(folder,t,ix)
        except ValueError as exc:
            if t=="SPY":raise
            # All checks still apply. Discard early history, never repair with interpolated prices.
            p,s=prices(folder,t,ix[-1200:])
            s["shortReason"]=str(exc)
        s["from"]=str(p.index[0].date())
        stats[t]=s
        adj[t]=p
        if t!="SPY":
            records=filings(folder,t)
            enrich(folder,t,records)
            facts[t]=records
            s["name"],s["group"],_=UNIVERSE[t]
            s["sec"]=asof(records,day)
            events=read(folder/f"{t}.yahoo.json")["chart"]["result"][0].get("events",{})
            splits=[str(d.date()) for d in dates([v["date"] for v in events.get("splits",{}).values()],"America/New_York")]
            s["val"]=valuation(records,day,s["close"],splits)
    return pd.DataFrame(adj,index=ix),fx,ref,stats,facts


def cluster(t):
    group=UNIVERSE[t][1]
    return "半导体" if group.startswith(("芯片","半导体")) else group


def capped(selection,vol,core=False):
    """Use equal risk budgets in the basic pool and inverse vol for momentum."""
    w=pd.Series(0.,index=TICKERS)
    if not selection:return w
    goal=min(1.,len(selection)/(7. if core else 4.))
    single,sector=(.15,.4) if core else (.30,.45)
    for _ in range(12):
        room=goal-w.sum()
        active=[t for t in selection if w[t]<single-1e-10 and
                sum(w[s] for s in selection if cluster(s)==cluster(t))<sector-1e-10]
        if not active or room<1e-9:break
        base=1/vol.loc[active].clip(lower=.15)
        if core:base[:]=1.
        add=(room*base/base.sum()).clip(upper=single-w.loc[active])
        for group in set(map(cluster,active)):
            names=[t for t in active if cluster(t)==group]
            used=sum(w[s] for s in selection if cluster(s)==group)
            add.loc[names]*=max(0,min(1,(sector-used)/add.loc[names].sum()))
        w.loc[active]+=add
    return w


def screen(adj,f,facts,k):
    day=str(adj.index[k].date())
    x=pd.DataFrame(f[k,1:],index=TICKERS,columns=["mom","excess","trend","vol","peak"])
    sec={t:asof(facts[t],day) for t in TICKERS}
    for field in ("growth","margin","marginPrior"):
        x[field]=[sec[t][field] if sec[t] else np.nan for t in TICKERS]
    x["delta"]=x.margin-x.marginPrior
    x["half"]=(adj.iloc[k,1:]/adj.iloc[k-126,1:]-1)
    x["year"]=adj.iloc[k,1:]/adj.iloc[k-252,1:]-1
    valid=x.notna().all(axis=1)
    p=x.loc[valid].rank(pct=True)
    x["score"]=100*(.25*p.excess+.15*p.mom+.2*p.growth+.2*p.margin+.2*(1+1/len(p)-p.vol)) if len(p) else np.nan
    reasons={}
    picks=[]
    count=Counter()
    for t,r in x.sort_values("score",ascending=False,kind="stable").iterrows():
        issues=[]
        if not valid[t]:issues.append("缺可比财报" if not sec[t] else "历史不足")
        else:
            if r.growth<=0:issues.append("营收未增长")
            if r.margin<.10:issues.append("营业利润率低于 10%")
            if r.delta<=-.10:issues.append("营业利润率降幅达 10 个百分点")
            if r.trend<=0:issues.append("低于 200 日线")
            if r.excess<=0:issues.append("半年落后 SPY")
            if r.vol>.70:issues.append("年化波动超过 70%")
        if not issues:
            if count[cluster(t)]>=2:issues.append("同组已有两家")
            elif len(picks)>=6:issues.append("排序未进前六")
            else:
                picks.append(t)
                count[cluster(t)]+=1
        reasons[t]=issues
    base=list(x.index[valid & (x.growth>0) & (x.margin>=.10) & (x.delta>-.10) & (x.vol<=.50)])
    x["basic"]=capped(base,x.vol,True)
    x["tilt"]=capped(picks,x.vol)
    w=.7*x.basic+.3*x.tilt
    # The two names and budgets are discretionary. Do not pretend the model picked them.
    x["focus"]=.75*w
    for t,budget in (("GOOGL",.15),("NVDA",.10)):
        r=x.loc[t]
        if (valid[t] and r.growth>=.10 and r.margin>=.20 and
                (sec[t]["opGrowth"] or 0)>0 and r.vol<=1.0):
            x.loc[t,"focus"]=min(.25,.75*w[t]+budget*(.5 if r.vol>.70 else 1.))
    return x,reasons,picks,w


def budget_ratio(dd,shock,limit=LIMIT):
    # dd is the positive percentage loss from a cash-flow-adjusted USD high water mark.
    if dd>=limit*.9-1e-12:return 0.
    return float(np.clip((1-(1-limit*.9)/(1-dd))/shock,0.,1.))


def simulate(usd,trades,shock=None,fee=FEE,benchmark=None):
    """Run positions from T+1 close. A daily de-risk signal acts at the next close."""
    start=min(trades)
    changes=usd.pct_change(fill_method=None).to_numpy()
    nav=peak=1.
    w=np.zeros(len(COLS))
    values=[]
    order=None
    cuts=0
    activity=0.
    for k in range(start,len(usd)):
        ret=changes[k]
        require(not (np.isnan(ret)&(w>1e-9)).any(),"持有期间缺少行情")
        gross=1+w@np.nan_to_num(ret,nan=0.)
        nav*=gross
        w=w*(1+np.nan_to_num(ret,nan=0.))/gross
        if order is not None:
            ratio=1.
            for _ in range(6):
                amount=abs(order*ratio-w).sum()
                ratio=1-fee*amount
            nav*=ratio
            activity+=amount
            w=order
        peak=max(nav,peak)
        values.append(nav)
        order=None
        cap=budget_ratio(1-nav/peak,shock) if shock else 1.
        if k in trades:
            if benchmark=="SPY":
                if k==start:order=np.r_[1.,np.zeros(len(TICKERS))]
            elif benchmark in ("equal","equalStress","equalReserve"):
                ok=usd.iloc[k,1:].notna().to_numpy().astype(float)
                order=np.r_[0.,ok/ok.sum()*cap]
            else:order=np.r_[0.,np.asarray(trades[k])*cap]
        elif shock and w.sum()>cap+.02:
            order=w*(cap/w.sum())
            cuts+=1
    path=pd.Series(values,index=usd.index[start:])
    years=(path.index[-1]-path.index[0]).days/365.2425
    dd=path/path.cummax()-1
    trough=dd.idxmin()
    return path,dict(cagr=path.iloc[-1]**(1/years)-1,dd=dd.min(),worst=path.pct_change(252).min(),
                     peak=str(path.loc[:trough].idxmax().date()),bottom=str(trough.date()),turnover=activity/years,cuts=cuts)


def walk(adj,fx,facts):
    f=factors(adj)
    ends=[i for i in month_ends(adj.index) if i>=252]
    windows={}
    orders={}
    for k in sorted(set(ends+[len(adj)-1])):
        x,reasons,picks,w=screen(adj,f,facts,k)
        windows[k]=x
        if k in ends and k+1<len(adj):orders[k]=w.to_numpy()
    # Independent learner: previous 60 matured cross sections, fit scaling inside each window.
    rows=[]
    for j,k in enumerate(ends[:-3]):
        exit_day=ends[j+3]+1
        if exit_day>=len(adj):break
        gross=adj.iloc[exit_day]/adj.iloc[k+1]
        train=windows[k].iloc[:,:7]
        y=gross.iloc[1:]-gross.SPY
        ok=train.notna().all(axis=1)&y.notna()
        if ok.sum()>=8:rows.append((exit_day,train.loc[ok].to_numpy(),y[ok].to_numpy(),k))
    logs=[]
    errors=[]
    for k,x0 in windows.items():
        past=[r for r in rows if r[0]<=k][-60:]
        if len(past)<36:continue
        xt=x0.iloc[:,:7].dropna()
        pred,model=fit(past,xt.to_numpy())
        model.update(date=str(adj.index[k].date()),lastOutcome=str(adj.index[model["lastOutcome"]].date()),
                     preview=k not in ends,prediction=dict(zip(xt.index,pred.tolist())))
        logs.append(model)
        for row in rows:
            if row[3]==k and len(row[2])==len(pred):
                errors.append([np.mean((pred-row[2])**2),np.mean(row[2]**2)])
    require(len(errors)>=12,"模型检验区间不足")
    rmse=np.sqrt(np.mean(errors,axis=0))
    return (x,reasons,picks,w,orders,logs,dict(n=len(errors),rmse=rmse[0],zero=rmse[1]),
            {k:windows[k].tilt.to_numpy() for k in orders},{k:windows[k].focus.to_numpy() for k in orders})


def build(folder):
    adj,fx,ref,assets,sec=market(folder)
    x,reasons,leaders,w,orders,logs,metrics,tilts,focus=walk(adj,fx,sec)
    value_orders,coverage=panel(folder,adj,sec,set(orders)|{len(adj)-1},assets)
    picks=list(w[w>0].sort_values(ascending=False,kind="stable").index)
    usd=adj  # All account returns are USD. FX is applied only at account funding.
    curves,stats={},{}
    for mode,shock in {**MODES,"full":None,"equal":None,"SPY":None,
                       "equalStress":MODES["stress"],"equalReserve":MODES["reserve"],
                       "tiltStress":MODES["stress"],"tiltReserve":MODES["reserve"],
                       "focusStress":MODES["stress"],"focusReserve":MODES["reserve"],
                       **{name:MODES["reserve"] for name in value_orders}}.items():
        selected=tilts if mode.startswith("tilt") else orders
        if mode.startswith("focus"):selected=focus
        if mode in value_orders:selected=value_orders[mode]
        y,stats[mode]=simulate(usd,selected,shock,benchmark=mode)
        curves[mode]=y.round(7).tolist()
        if mode in MODES:stats[mode]["higherFee"]=simulate(usd,selected,shock,fee=.008)[1]["cagr"]
    curves["dates"]=[str(d.date()) for d in y.index]
    for t in TICKERS:
        s=assets[t]
        s.update({a:float(b) if pd.notna(b) else None for a,b in x.loc[t].items()})
        history=usd[t].dropna()
        s.update(reasons=reasons[t],weight=w[t],usdYear=history.iloc[-1]/history.iloc[-253]-1,
                 lowYear=history.pct_change(252).min(), drawdown=(history/history.cummax()-1).min(),
                 ret21=adj[t].iloc[-1]/adj[t].iloc[-22]-1,
                 line=s["close"]/(1+s["trend"]))
    day=str(adj.index[-1].date())
    # Retrospective stress on today's fixed weights. No performance claim for this ex-post selection.
    last=usd.tail(1200)
    require(last[picks].notna().all().all(),"当前组合历史缺口")
    fixed=last[picks].div(last[picks].iloc[0]).sub(1).mul(w[picks],axis=1).sum(axis=1)
    corr=last[picks].pct_change().tail(126).corr()
    pairs=[{"pair":a+" / "+b,"value":corr.loc[a,b]} for i,a in enumerate(picks) for b in picks[:i]]
    stress={}
    for mode,shock in MODES.items():
        ratio=budget_ratio(0,shock)
        levels=1+fixed*ratio
        stress[mode]={"ratio":ratio,"fixedDD":(levels/levels.cummax()-1).min(),
                      "vol":(last[picks].pct_change().tail(126)@w[picks]).std()*np.sqrt(252)*ratio}
    when=review_dates(max(day,EARLIEST),3)
    return dict(version=VERSION,id=folder.name,date=day,fx=ref,assets=assets,picks=picks,leaders=leaders,
                earliest=EARLIEST,coverage=coverage,
                schedule=[{"review":d,"trade":next_session(d)} for d in when],stats=stats,curves=curves,
                model=metrics,latest=logs[-1],stress=stress,pairs=pairs,spyHalf=adj.SPY.iloc[-1]/adj.SPY.iloc[-127]-1,
                prices={t:(last[t]/last[t].iloc[0]).round(7).tolist() for t in COLS},
                dates=[str(d.date()) for d in last.index],historyStart=str(adj.index[0].date())),logs
