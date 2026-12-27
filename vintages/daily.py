"""Daily close trigger, next open execution, same scheduled exit as immediate."""
import json
import pandas as pd
import numpy as np
from .levels import levels,UNIVERSE,BASE,DAY,urls,readfile,dates,OUT,verify,FIN,fingerprint
from .pilot import data
DEST=OUT.parent/"daily"

def market(t):
    cik=UNIVERSE[t][2]
    def fetch(k):
        return json.loads(readfile(BASE/DAY,t+"."+k,urls(t,cik,k)))
    a=fetch("y")["chart"]["result"][0]
    p=pd.DataFrame(a["indicators"]["quote"][0],index=dates(a["timestamp"],"America/New_York"))
    p["adj"]=a["indicators"]["adjclose"][0]["adjclose"]
    p=p.sort_index().loc["2022-03-07":DAY]
    s=pd.DataFrame(fetch("sa")["data"])
    s=s.set_index(pd.to_datetime(s.t)).reindex(p.index)
    p["dayLow"]=p.low*p.adj/p.close
    p["dayHigh"]=p.high*p.adj/p.close
    p["entry"]=p.open*p.adj/p.close
    p["gap"]=(p.open/s.o-1).abs()
    p["day"]=p.index
    p["nextOpen"]=p.entry.shift(-1)
    p["buy"]=p.day.shift(-1)
    q=levels(p[["adj","dayLow","dayHigh","volume"]])
    for k in ("breakout","reclaim","volumeBreak","floor60","ceiling60","priorMedianVolume"):p[k]=q[k]
    return p

def main():
    DEST.mkdir(exist_ok=True)
    b=data()
    records=[]
    for t,g in b[b.change>0].groupby("t"):
        p=market(t)
        for r in g.itertuples():
            w=p.loc[r.signal:r.exit1].iloc[:-1]
            verify(w.index[1]==pd.Timestamp(r.trade) and w.buy.iloc[-1]==pd.Timestamp(r.exit1),"session")
            for k in ["breakout","reclaim","volumeBreak"]:
                hits=w[w[k].eq(True)&(w.buy<pd.Timestamp(r.exit1))]
                event=hits.index[0] if len(hits) else None
                buy=p.at[event,"buy"] if len(hits) else None
                for h in [1,2]:
                    end=getattr(r,"exit"+str(h))
                    if pd.isna(end):continue
                    base=getattr(r,"ret"+str(h))
                    mae=getattr(r,"mae"+str(h))
                    ret=risk=0.
                    if buy is not None:
                        verify(event<buy<pd.Timestamp(end) and p.at[buy,"gap"]<=.001,"execution mismatch "+t+str(buy))
                        entry=p.at[buy,"entry"]
                        ret=p.loc[end,"entry"]/entry-1
                        risk=min(0,ret,p.loc[buy:end,"adj"].iloc[:-1].min()/entry-1)
                    verify(np.isclose(base,p.loc[end,"entry"]/p.loc[r.trade,"entry"]-1),"baseline")
                    records.append(dict(t=t,key=k,h=h,signal=r.signal,trade=r.trade,event=event,buy=buy,exit=end,hit=buy is not None,base=base,gain=ret,delta=ret-base,mae=risk,baseMae=mae))
    x=pd.DataFrame(records)
    x.to_csv(DEST/"trials.csv",index=False)
    m=x.groupby(["key","h","trade"])[["hit","base","gain","delta","mae","baseMae"]].mean().reset_index()
    m.to_csv(DEST/"monthly.csv",index=False)
    for (k,h),g in x.groupby(["key","h"]):
        u=m[(m.key==k)&(m.h==h)]
        print(k,h,len(g),g.hit.sum(),len(u),sum(u.delta>0),u[["base","gain","delta","mae","baseMae"]].mean().round(5).tolist(),"hit paired",round(g[g.hit].delta.mean(),5),"missed",round(g[~g.hit].base.mean(),5),"split",u.groupby(u.trade<"2025").delta.mean().round(4).to_dict())
if __name__=="__main__":main()
