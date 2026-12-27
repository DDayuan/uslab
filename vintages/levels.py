"""Tech-only event study. Raw observations and matched monthly spreads, no portfolio."""
import json
import pandas as pd
import numpy as np
from audit import dates
from discovery.collect import BASE,readfile,urls
from discovery.panel import DAY
from validation.run import icstats
from .build import OUT,FIN,verify,UNIVERSE,fingerprint

DEST=OUT.parent/"levels"
FLAGS=["support","breakout","below","resistance","reclaim","reject","volumeBreak"]

def levels(p):
    prior=p.adj.shift()
    lo=prior.rolling(60).min()
    hi=prior.rolling(60).max()
    vol=prior.pct_change(fill_method=None).rolling(60).std()
    med=p.volume.shift().rolling(60).median()
    a=p.assign(floor60=lo,ceiling60=hi,sigma=vol,priorMedianVolume=med)
    a["support"]=p.adj.between(lo,lo*(1+vol))
    a["breakout"]=p.adj>hi
    a["below"]=p.adj<lo
    a["resistance"]=p.adj.between(hi*(1-vol),hi)
    a["reclaim"]=(p.dayLow<lo)&(p.adj>=lo)
    a["reject"]=(p.dayHigh>hi)&(p.adj<=hi)
    a["volumeBreak"]=a.breakout&(p.volume>med)
    return a.dropna()

def signals():
    src=json.loads((FIN/"sources.json").read_bytes())
    verify(src["panel"]==fingerprint(FIN/"panel.csv"),"panel")
    d=pd.read_csv(FIN/"panel.csv",usecols=["t","signal","trade","adj","entry"])
    d=d[d.t.isin(UNIVERSE)&d.trade.notna()].sort_values(["t","signal"])
    g=d.groupby("t")
    for h in (1,2):
        d["exit"+str(h)]=g.trade.shift(-h)
        d["ret"+str(h)]=g.entry.shift(-h)/d.entry-1
    b=pd.read_csv(OUT.parent/"pilot"/"observations.csv")
    verify((b.usableFrom<=b.signal).all() and (b.signal<b.trade).all(),"timing")
    d=d[d.signal.isin(b.signal.unique())].merge(b[["t","signal","change","ret1","ret2","mae1","mae2"]],
           on=["t","signal"],how="left",validate="one_to_one",suffixes=("","_pilot"))
    rows=[]
    for t,v in d.groupby("t"):
        meta=json.loads((BASE/DAY/(t+".y.meta")).read_bytes())
        verify(meta==src["inputs"][t+".y.meta"],"vintage")
        a=json.loads(readfile(BASE/DAY,t+".y",urls(t,UNIVERSE[t][2],"y")))["chart"]["result"][0]
        p=pd.DataFrame(a["indicators"]["quote"][0],index=dates(a["timestamp"],"America/New_York")).sort_index()
        p["adj"]=a["indicators"]["adjclose"][0]["adjclose"]
        adj=p.adj/p.close
        p=p.assign(dayLow=p.low*adj,dayHigh=p.high*adj)
        q=levels(p.loc["2022-03-07":DAY,["adj","dayLow","dayHigh","volume"]])
        z=q.loc[pd.to_datetime(v.signal)].copy()
        verify(np.allclose(v.adj,z.adj),"price mismatch")
        z.index=v.index
        rows.append(v.join(z.drop(columns="adj")))
    x=pd.concat(rows).sort_values(["trade","t"])
    verify(x.groupby("signal").size().eq(len(UNIVERSE)).all(),"incomplete month")
    for h in ("1","2"):
        k=x.change.notna()
        verify(np.allclose(x.loc[k,"ret"+h],x.loc[k,"ret"+h+"_pilot"],equal_nan=True),"prior labels")
    return x

def compare(x):
    rows=[]
    for pool,a in [("tech",x),("epsUp",x[x.change>0]),("notUp",x[x.change<=0])]:
        for flag in FLAGS:
            for h in ("1","2"):
                for dt,m in a.dropna(subset=["ret"+h]).groupby("trade"):
                    if flag=="volumeBreak":m=m[m.breakout]
                    sel=m[flag]
                    if not sel.any() or sel.all():continue
                    y=m["ret"+h]
                    risk=m["mae"+h]
                    rows.append(dict(pool=pool,flag=flag,h=int(h),trade=dt,exit=m["exit"+h].iloc[0],
                         count=sel.sum(),baseCount=(~sel).sum(),names=" ".join(m.t[sel]),controls=" ".join(m.t[~sel]),
                         gain=y[sel].mean(),base=y[~sel].mean(),diff=y[sel].mean()-y[~sel].mean(),
                         mae=risk[sel].mean() if pool!="tech" else None,baseMae=risk[~sel].mean() if pool!="tech" else None))
    return pd.DataFrame(rows)

def main():
    DEST.mkdir(exist_ok=True)
    x=signals()
    m=compare(x)
    x.to_csv(DEST/"signals.csv",index=False)
    m.to_csv(DEST/"monthly.csv",index=False)
    out=[]
    for (pool,k,h),a in m.groupby(["pool","flag","h"]):
        s=a["diff"]
        z=dict(pool=pool,flag=k,h=h,n=len(a),obs=a["count"].sum(),unique=len(set(" ".join(a.names).split())),
               wins=(s>0).sum(),gain=a.gain.mean(),base=a.base.mean(),diff=s.mean(),median=s.median(),
               mae=a.mae.mean(),baseMae=a.baseMae.mean(),worst=a.gain.min(),omitBest=s.drop(s.idxmax()).mean(),
               early=s[a.trade<"2025"].mean(),late=s[a.trade>="2025"].mean(),
               even=s[pd.to_datetime(a.trade).dt.month%2==0].mean(),odd=s[pd.to_datetime(a.trade).dt.month%2==1].mean(),
               hac=icstats(s,h)["hacT"] if len(s)>1 else None)
        out.append(z)
    r=pd.DataFrame(out)
    r.to_csv(DEST/"results.csv",index=False)
    print(len(x),len(x[x.change>0]),x.signal.min(),x.signal.max())
    print(r[r.pool=="epsUp"].drop(columns=["pool"]).round(4).to_string(index=False))
    print(r[(r.pool=="tech")&(r.h==2)][["flag","n","obs","diff","wins"]].round(4).to_string(index=False))
if __name__=="__main__":main()
