"""Read archived daily observations, keeping newly collected data separate from F2."""
from unittest.mock import patch
import numpy as np
import pandas as pd
from audit import require,checked,dates
from feeds import CACHE,read
from sessions import calendar,month_ends,completed
from cashroa.filings import filings
from fundamentals import collect as api
from fundamentals.data import START,ALL,UNIVERSE,supplement,observation,indicators,_splits
from .alpaca import confirm

ARCHIVE=api.ROOT/"20261218T131205155439"
STORE=CACHE/"risklab"
SYMBOLS=sorted(UNIVERSE)
NAMES=sorted(ALL)

def collect():
    # Standalone process. Only the destination is overridden, never source or validation rules.
    with patch.object(api,"ROOT",STORE):
        return api.collect()

def stitch(old,new,ix,t):
    require(new.index.is_unique and old.index.is_unique and not new.empty,t+" 重复或无记录")
    joint=old.index.intersection(new.index).intersection(ix).sort_values()
    require(len(joint)>1 and new.index.max()>=ix[-1],t+" 复核没有重叠区间或末日")
    a,b=old.loc[joint],new.loc[joint]
    require((a.c/b.c-1).abs().max()<=.001 and
            (a.a.pct_change(fill_method=None)-b.a.pct_change(fill_method=None)).abs().max()<=.001,t+" 存档冲突")
    cutoff=new.index.min()
    return checked(pd.concat([old[old.index<cutoff],new]),ix,t),len(joint)

def load(folder,prompt=False,*,quotes_only=False):
    old=api.verify(ARCHIVE)
    with patch.object(api,"ROOT",STORE):
        m=api.verify(folder)
    day=m["session"]
    require(not old["errors"] and not m["errors"] and day>=old["session"] and
            completed(m["started"])==day==completed(m["finished"]),"批次不完整或跨收盘")
    ix=calendar().sessions_in_range(START,day)
    full,raw,checks,rows={},{},[],[]
    periods=[(str(ix[i].date()),str(ix[i+1].date())) for i in month_ends(ix) if i+1<len(ix)]+[(day,None)]
    for t in ["SPY",*NAMES]:
        q=read(folder/f"{t}.yahoo.json")["chart"]["result"][0]
        meta=q["meta"]
        require(meta["symbol"]==t and meta["currency"]=="USD" and meta["exchangeTimezoneName"]=="America/New_York"
                and meta["instrumentType"]==("ETF" if t=="SPY" else "EQUITY"),"行情标识 "+t)
        y=pd.DataFrame(q["indicators"]["quote"][0],index=dates(q["timestamp"],"America/New_York"))
        y["adj"]=q["indicators"]["adjclose"][0]["adjclose"]
        y=checked(y[["close","volume","adj"]],ix,t)
        def sa(root):
            z=pd.DataFrame(read(root/f"{t}.check.json")["data"])
            z.index=pd.to_datetime(z.t)
            return z[["c","a"]].sort_index()
        recent=sa(folder)
        s,overlap=stitch(sa(ARCHIVE),recent,ix,t)
        gap=(s.c/y.close-1).abs().max()
        drift=(y.adj.pct_change()-s.a.pct_change()).abs().max()
        require(gap<=.001 and drift<=.001 and abs(y.close.iloc[-1]-s.c.iloc[-1])<=.011,t+" 双源冲突")
        checks.append(dict(t=t,overlap=overlap,archiveDays=int((ix<recent.index.min()).sum()),
                           newStart=str(recent.index.min().date()),gap=gap,drift=drift,close=y.close.iloc[-1],second=s.c.iloc[-1]))
        raw[t]=y.close
        full[t]=y.adj
        if not quotes_only and t in UNIVERSE:
            h=filings(folder,t,day)
            supplement(folder,t,h)
            split=_splits(q,day)
            rows.extend(observation(h,t,d,buy,y,split) for d,buy in periods)
    status=confirm(pd.DataFrame(raw).loc[ix[-1]-pd.DateOffset(months=3):],prompt)
    if quotes_only:
        require(status.get("status")=="SIP 核验通过","未完成 Alpaca 核验")
        return status
    frame=indicators(pd.DataFrame(rows)).sort_values(["signal","t"])
    require((frame.filed.isna()|(frame.filed<frame.signal)).all(),"财报日期错误")
    return m,pd.DataFrame(full),frame,pd.DataFrame(checks),status
