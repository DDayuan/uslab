"""Two monthly tests. No parameter search or portfolio changes."""
import json
import pandas as pd
import numpy as np
from validation.run import icstats,rank,corr
from .build import OUT,FIN,verify,fingerprint,UNIVERSE
from .link import split_dates
from discovery.collect import readfile,BASE,urls
from discovery.panel import DAY
from audit import dates

def data():
    manifest=json.loads((OUT/"manifest.json").read_bytes())
    verify(manifest["vintages/output/revisions.csv"]==fingerprint(OUT/"revisions.csv"),"revision integrity")
    src=json.loads((FIN/"sources.json").read_bytes())
    verify(src["panel"]==fingerprint(FIN/"panel.csv"),"panel integrity")
    r=pd.read_csv(OUT/"revisions.csv")
    r=r[(r.metric=="eps")&(r.prior>0)&r.change.notna()].copy()
    splits=split_dates()
    r=r[~r.apply(lambda z:any(z.priorDate<dt<=z.date for dt in splits[z.t]),axis=1)]
    old=r.set_index(["t","target","date"]).change.to_dict()
    r["previous"]=[old.get((z.t,z.target,z.priorDate)) for z in r.itertuples()]
    r=r[r.period=="Current Quarter"].copy()
    r["month"]=r.date.str[:7]
    p=pd.read_csv(FIN/"panel.csv",usecols=["t","adj","entry","signal","trade"])
    p=p[p.t.isin(UNIVERSE)&p.trade.notna()].copy()
    px=p.pivot(index="signal",columns="t",values="adj")
    op=p.pivot(index="signal",columns="t",values="entry")
    prices={}
    for t,(_,_,cik) in UNIVERSE.items():
        raw=readfile(BASE/DAY,t+".y",urls(t,cik,"y"))
        a=json.loads(raw)["chart"]["result"][0]
        prices[t]=pd.Series(a["indicators"]["adjclose"][0]["adjclose"],index=dates(a["timestamp"],"America/New_York"))
    p=p.sort_values(["t","signal"])
    p["month"]=p.signal.str[:7]
    g=p.groupby("t")
    p["recent"]=g.adj.pct_change(fill_method=None)
    for h in [1,2]:
        p["exit"+str(h)]=g.trade.shift(-h)
        p["ret"+str(h)]=g.entry.shift(-h)/p.entry-1
    b=r.merge(p,on=["t","month"],validate="one_to_one")
    b=b[b.usableFrom<=b.signal].copy()
    verify((b.signal<b.trade).all() and (b.date>b.priorDate).all() and not b.duplicated(["t","signal"]).any(),"timing")
    for h in [1,2]:
        def loss(z):
            end=z["exit"+str(h)]
            if pd.isna(end):return np.nan
            c=prices[z.t].loc[z.trade:end].iloc[:-1]
            verify(c.notna().all() and len(c)>0,"daily")
            return min(0,c.min()/z.entry-1,z["ret"+str(h)])
        b["mae"+str(h)]=b.apply(loss,axis=1)
    return b

def evaluate(b):
    out=[]
    for name,mask in [("up",b.change.notna()),("repeat",b.previous.notna()),("dip",b.recent<0)]:
        f=b[mask].copy()
        f["selected"]=(f.change>0)&((f.previous>0) if name=="repeat" else True)
        for h in [1,2]:
            for day,m in f.dropna(subset=["ret"+str(h)]).groupby("trade"):
                s=m.selected
                if not s.any() or s.all():continue
                y=m["ret"+str(h)]
                risk=m["mae"+str(h)]
                out.append(dict(test=name,h=h,trade=day,exit=m["exit"+str(h)].iloc[0],n=int(s.sum()),controlN=int((~s).sum()),
                    tickers=" ".join(m.t[s]),control=" ".join(m.t[~s]),gain=y[s].mean(),base=y[~s].mean(),
                    diff=y[s].mean()-y[~s].mean(),mae=risk[s].mean(),baseMae=risk[~s].mean(),
                    rankIC=corr(rank(m.change),rank(y)) if len(m)>=3 else np.nan))
    return pd.DataFrame(out)

def main():
    b=data()
    dest=OUT.parent/"pilot"
    dest.mkdir(exist_ok=True)
    b.to_csv(dest/"observations.csv",index=False)
    r=evaluate(b)
    r.to_csv(dest/"monthly.csv",index=False)
    print(b.signal.min(),b.signal.max(),b.t.nunique(),len(b),b.signal.nunique())
    for (k,h),m in r.groupby(["test","h"]):
        d=m["diff"]
        print(k,h,len(m),m.n.sum(),m.controlN.sum(),"wins",sum(d>0),"t",round(icstats(d,h)["hacT"],2),
            "pct gain base diff median risk baseRisk worst",np.round(100*np.array([m.gain.mean(),m.base.mean(),d.mean(),d.median(),m.mae.mean(),m.baseMae.mean(),m.gain.min()]),2),
            "before/after25",(100*d.groupby(m.trade<"2025").mean()).round(2).to_dict(),"ic",round(m.rankIC.mean(),3))
    print("unchanged analyst counts")
    a=evaluate(b[~b.countChanged.astype(bool)])
    print(a.groupby(["test","h"])["diff"].agg(["size","mean"]).round(4))
if __name__=="__main__":main()
