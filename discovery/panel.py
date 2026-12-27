"""As-of SEC and independently cross-checked daily price panel, built offline."""
from pathlib import Path
from unittest.mock import patch
import json
import numpy as np
import pandas as pd
from cashroa import filings as cf
from factorlab import data as base
from fundamentals import data as fd
from audit import dates,require,checked
from feeds import digest,save,read
from sessions import calendar,month_ends,next_session
from .collect import BASE,readfile,urls,UNIVERSE,CIKS,LIST,inventory

HERE=Path(__file__).resolve().parent
DAY="2026-12-18"
OUT=HERE/"output"/DAY
START="2022-03-07"
def inputs(root,r,ix,registry,*,asof=DAY):
    t=r["t"]
    def get(k):return json.loads(readfile(root,t+"."+k,urls(t,r["cik"],k)))
    a=get("y")["chart"]["result"][0]
    meta=a["meta"]
    require(meta["symbol"]==t and meta["currency"]=="USD" and meta["exchangeTimezoneName"]=="America/New_York" and meta["instrumentType"]=="EQUITY","ticker/currency")
    ind=a["indicators"]
    y=pd.DataFrame(ind["quote"][0],index=dates(a["timestamp"],"America/New_York"))
    y["adj"]=ind["adjclose"][0]["adjclose"]
    y=y.sort_index()
    s=pd.DataFrame(get("sa")["data"])
    s.index=pd.to_datetime(s.t)
    since=max(y.index.min(),s.index.min(),ix[0])
    period=ix[ix>=since]
    require(len(period)>1,"insufficient dates")
    z=checked(y[["close","adj","open","low","high","volume"]],period,t)
    b=checked(s[["c","a","o"]],period,t)
    require(((z.high>z.low)&(z.open>=z.low-.005)&(z.open<=z.high+.005)).all(),"range")
    close=(z.close/b.c-1).abs().max()
    op=(z.open/b.o-1).abs().max()
    ret=(z.adj.pct_change()-b.a.pct_change()).abs().max()
    require(close<=.001 and abs(z.close.iloc[-1]-b.c.iloc[-1])<=.011,"close mismatch")
    require(ret<=.001,"returns mismatch")
    # Validate execution opens only on dates the strategy actually uses.
    execution=ix[[i+1 for i in month_ends(ix) if i+1<len(ix)]].intersection(period)
    require(len(execution)>0 and (z.open[execution]/b.o[execution]-1).abs().max()<=.001,"execution mismatch")
    sec=get("sec")
    require(int(sec["cik"])==r["cik"],"CIK")
    def source(path):
        require(path.name==t+".sec.json","unexpected source")
        return sec
    with patch.object(cf,"UNIVERSE",registry),patch.object(cf,"read",source),patch.object(base,"read",source),patch.object(fd,"read",source),patch.object(fd,"ALL",registry):
        h=cf.filings(root,t,asof)
        fd.supplement(root,t,h)
        splits=fd._splits(a,asof)
        rows=[]
        for i in month_ends(ix)+[len(ix)-1]:
            d=ix[i]
            if d<since or (y.index<d).sum()<60:continue
            trade=str(ix[i+1].date()) if i+1<len(ix) else None
            rec=fd.observation(h,t,str(d.date()),trade,z,splits)
            rec["close"]=z.close.at[d]
            rec["adj"]=z.adj.at[d]
            rec["entry"]=z.open.iloc[z.index.get_loc(d)+1]*z.adj.iloc[z.index.get_loc(d)+1]/z.close.iloc[z.index.get_loc(d)+1] if trade else None
            rows.append(rec)
    require(any("filed" in r for r in rows),"no qualifying statements")
    return rows,dict(first=str(period[0].date()),sessions=len(period),closeGap=close,returnGap=ret,openGap=op,
                     reports=len(rows),lastFiled=rows[-1].get("filed"),firstYahoo=str(y.index.min().date()))

def main():
    root=BASE/DAY
    OUT.mkdir(exist_ok=True,parents=True)
    rows=inventory(root)
    registry={r["t"]:(r["name"],r["sector"],r["cik"]) for r in rows}
    ix=calendar().sessions_in_range(START,DAY)
    combined,quality=[],[]
    for i,r in enumerate(rows):
        try:
            obs,q=inputs(root,r,ix,registry)
            combined.extend(obs)
            quality.append(dict(r,ok=True,**q))
        except (FileNotFoundError,ValueError,KeyError,IndexError,TypeError) as exc:
            quality.append(dict(r,ok=False,reason=str(exc)[:175]))
        if i%100==99:print(i+1,len(combined),flush=True)
    pd.DataFrame(quality).to_csv(OUT/"coverage.csv",index=False,encoding="utf-8-sig")
    df=fd.indicators(pd.DataFrame(combined)).sort_values(["signal","t"])
    require((df.filed.isna()|(df.filed<df.signal)).all() and not df.duplicated(["signal","t"]).any(),"time")
    df.to_csv(OUT/"panel.csv",index=False)
    receipts={p.name:read(p) for p in root.glob("*.meta")}
    save(OUT/"sources.json",dict(day=DAY,inputs=receipts,panel=digest((OUT/"panel.csv").read_bytes()),pool=digest((root/"pool.json").read_bytes())))
    print(df.t.nunique(),len(df),df.groupby("signal").size().tail())
    print(pd.DataFrame(quality).get("reason",pd.Series(dtype=str)).value_counts().head(10))
if __name__=="__main__":main()
