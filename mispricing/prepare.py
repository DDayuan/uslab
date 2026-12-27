from pathlib import Path
import pandas as pd, numpy as np
from risklab.sources import STORE,load,SYMBOLS
from cashroa.replay import stats
from feeds import save,digest
from audit import require

OUT=Path(__file__).resolve().parent/"output"
BATCH="20261219T120508111705"

def run():
    m,px,d,checks,status=load(STORE/BATCH)
    OUT.mkdir(exist_ok=True)
    px=px[SYMBOLS]
    signals=sorted(d.signal.unique())
    dates=dict(zip(d.signal,d.trade))
    rows=[]
    for i,s in enumerate(signals):
        if i<12:continue
        g=d[d.signal==s].set_index("t").copy()
        hist=d[d.signal.isin(signals[i-12:i])]
        hist=hist.groupby("t").value.agg(["median","count"])
        g["priorMedian"]=hist["median"].where(hist["count"]==12)
        g["month"]=px.loc[s]/px.loc[signals[i-1]]-1
        g["peer"]=g.groupby("group").month.transform("median")
        g["relative"]=g.month-g.peer
        g["eligible"]=g[["value","priorMedian","growth","cashChange","marginChange","relative"]].notna().all(axis=1)&(g.groupby("group").month.transform("size")>1)
        g["fall"]=g.eligible&(g.month<0)&(g.relative<0)
        g["cheap"]=g.fall&(g.value>0)&(g.value>g.priorMedian)
        g["resilient"]=g.cheap&(g.growth>=0)&(g.cashChange>=0)&(g.marginChange>=0)
        for h in [1,2]:
            e=dates[signals[i+h]] if i+h<len(signals) else None
            if pd.isna(e):continue
            g[f"r{h}"]=px.loc[e]/px.loc[dates[s]]-1
            g[f"exit{h}"]=e
        rows.append(g.reset_index())
    a=pd.concat(rows,ignore_index=True)
    a.to_csv(OUT/"events.csv",index=False,encoding="utf-8-sig")
    scores=[]
    for h in [1,2]:
        y="r"+str(h)
        for control in ["fall","cheap"]:
            z=a[a[y].notna()&a[control]].copy()
            z["other"]=z[y].where(~z.resilient)
            z["match"]=z.groupby(["signal","group"]).other.transform("mean")
            z=z[z.resilient&z.match.notna()].copy()
            z["diff"]=z[y]-z.match
            z.to_csv(OUT/f"{control}-{h}.csv",index=False)
            r=z.groupby("signal")["diff"].mean()
            scores.append(dict(h=h,control=control,events=len(z),months=len(r),premium=r.mean(),median=r.median(),wins=(r>0).sum(),later=r[r.index>="2024-12-31"].mean()))
    print(pd.DataFrame(scores).round(4).to_string(index=False))
    pd.DataFrame(scores).to_csv(OUT/"comparison.csv",index=False)
    entries=a[a.trade.notna()]
    dates=sorted(entries.trade.unique())
    px=px.loc[dates[0]:]
    px.to_csv(OUT/"prices.csv")
    for k in ["fall","cheap","resilient"]:
        w=entries.pivot(index="trade",columns="t",values=k).astype(float)[SYMBOLS]
        w=w.div(w.sum(axis=1).replace(0,1),axis=0)
        w.to_csv(OUT/(k+".csv"))
        capital=1.
        nav=pd.Series(index=px.index,dtype=float)
        for j,start in enumerate(dates):
            block=px.loc[start:dates[j+1] if j+1<len(dates) else px.index[-1]]
            curve=capital*(1+(block/block.iloc[0]-1)@w.loc[start])
            nav.loc[block.index]=curve
            capital=curve.iloc[-1]
        require(nav.notna().all(),"净值缺口")
        nav.to_csv(OUT/(k+"_check.csv"))
        print(k,len(w),int((w.sum(axis=1)>0).sum()),stats(nav))
    save(OUT/"source.json",dict(batch=m["id"],manifest=digest((STORE/BATCH/"manifest.json").read_bytes()),alpaca=status))
if __name__=="__main__":run()
