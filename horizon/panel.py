"""As-of panels. The only new market inputs are archived, earlier observations."""
import pandas as pd
import numpy as np
from audit import dates,checked,require
from feeds import read
from sessions import calendar
from cashroa.filings import filings
from fundamentals.collect import ROOT,UNIVERSE,verify
from fundamentals.data import START,BASE,verify_prior,market,observation,indicators,supplement

TRIM=("IBM","LRCX")
FIRST="2016-12-19"

def history(folder,t,ix,old_ix):
    recent=ix[ix>=START]
    y,splits,_=market(folder,t,recent,old_ix)
    if t in TRIM:return y,splits
    before=ix[ix<START]
    chart=read(folder/f"{t}.yahoo.json")["chart"]["result"][0]
    a=pd.DataFrame(chart["indicators"]["quote"][0],index=dates(chart["timestamp"],"America/New_York"))
    a["adj"]=chart["indicators"]["adjclose"][0]["adjclose"]
    a=checked(a[["close","adj","volume"]],ix,t)
    n=read(BASE/f"{t}.nasdaq.json")["data"]
    require(n["symbol"]==t,t+" 历史行情标的异常")
    q=pd.DataFrame(n["tradesTable"]["rows"])
    q.index=pd.to_datetime(q.date,format="%m/%d/%Y")
    q["close"]=q.close.str.replace(r"[$,]","",regex=True).astype(float)
    q=checked(q[["close"]],before,t)
    require((q.close/a.close.loc[before]-1).abs().max()<=.001,t+" 早期收盘与存档冲突")
    div=pd.Series(0.,index=ix)
    for v in chart.get("events",{}).get("dividends",{}).values():
        day=dates([v["date"]],"America/New_York")[0]
        if ix[0]<=day<=ix[-1]:
            require(day in ix and v["amount"]>0,t+" 分红日异常")
            div.at[day]+=v["amount"]
    drift=(a.adj.pct_change()+1-(a.close+div)/a.close.shift()).abs()
    require(drift.max()<=.001,t+" 分红复权不符")
    return a,splits

def schedule(day,month_end):
    last=pd.Timestamp(day)
    months=pd.period_range(FIRST,last+pd.DateOffset(months=4),freq="M")
    rows=[]
    for p in months:
        target=p.end_time.normalize() if month_end else p.start_time.replace(day=min(last.day,p.days_in_month))
        d=calendar().date_to_session(target,direction="previous")
        rows.append((d,calendar().next_session(d)))
    return rows

def build(folder):
    m=verify(folder)
    require(not m["errors"],"不完整批次")
    old=verify_prior(BASE)
    day=m["session"]
    ix=calendar().sessions_in_range(FIRST,day)
    old_ix=ix[(ix>=START)&(ix<=old["session"])]
    quotes,records,splits={},{},{}
    for t in UNIVERSE:
        quotes[t],splits[t]=history(folder,t,ix,old_ix)
        records[t]=filings(folder,t,day)
        supplement(folder,t,records[t])
    px=pd.DataFrame({t:q.adj for t,q in quotes.items()},index=ix)
    out=[]
    for name in ["asof","monthend"]:
        dateset=schedule(day,name=="monthend")
        for i,(d,buy) in enumerate(dateset):
            if i<3 or d>ix[-1] or dateset[i-3][0]<ix[0]:continue
            d1,d3=dateset[i-1][0],dateset[i-3][0]
            recent=px.loc[d]/px.loc[d1]-1
            prev=px.loc[d1]/px.loc[d3]-1
            vol=px.loc[d1:d].pct_change(fill_method=None).iloc[1:].std()
            labels={}
            for h in (1,2,3):
                end=dateset[i+h][1]
                labels[h]=(str(end.date()),px.loc[end]/px.loc[buy]-1 if end<=ix[-1] else None)
            for t in UNIVERSE:
                if d3<quotes[t].index[0]:continue
                row=observation(records[t],t,str(d.date()),str(buy.date()),quotes[t],splits[t])
                row.update(clock=name,recent=recent[t],prior2=prev[t],vol=vol[t])
                for h,(end,y) in labels.items():
                    row["end"+str(h)]=end
                    row["y"+str(h)]=None if y is None else y[t]
                out.append(row)
    df=indicators(pd.DataFrame(out))
    require((df.signal<df.trade).all() and (df.filed.isna()|(df.filed<df.signal)).all(),"时点异常")
    require(not df.duplicated(["clock","signal","t"]).any(),"重复面板")
    for h in ("1","2","3"):
        require((df["y"+h].notna()==(df["end"+h]<=day)).all(),"标签时点错误")
    return m,df,px
