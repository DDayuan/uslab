"""Fixed hypothesis. Calibration and evaluation are invoked separately."""
import json,sys
import numpy as np
import pandas as pd
from audit import require
from validation.run import rank,corr,icstats
from cashroa.replay import run,stats
from discovery.holdout import history
from discovery.research import CUT
from tech.market import UNIVERSE
from .collect import OUT,OLD,DAY,fingerprint

def fit(x,y):
    # Pool adjacent violators. Equal observations, equal weight within ties.
    tab=pd.DataFrame(dict(x=x,y=y)).groupby("x").y.agg(["sum","size"])
    blocks=[]
    for i,(s,n) in enumerate(tab.values):
        blocks.append([i,i,s,n])
        while len(blocks)>1:
            a,b=blocks[-2:]
            if a[2]/a[3]<=b[2]/b[3]:break
            blocks[-2:]=[[a[0],b[1],a[2]+b[2],a[3]+b[3]]]
    yhat=np.empty(len(tab))
    for i,j,s,n in blocks:yhat[i:j+1]=s/n
    return dict(x=list(tab.index),y=yhat.tolist(),baseline=float(np.mean(y)),n=len(x))

def predict(x,m):
    return np.interp(x,m["x"],m["y"],left=np.nan,right=np.nan)

def datasets(train):
    meta=json.loads((OUT/"inputs.json").read_bytes())
    require(meta["signals"]==fingerprint(OUT/"signals.csv") and meta["sourcePanel"]==fingerprint(OLD/"panel.csv"),"changed inputs")
    a=pd.read_csv(OUT/"signals.csv")
    d=pd.read_csv(OLD/"panel.csv",usecols=["signal","trade","entry","t"]).dropna(subset=["trade"])
    a=a[(a.trade<=CUT)==train].copy()
    d=d[(d.trade<=CUT)==train]
    op=d.pivot(index="trade",columns="t",values="entry")
    ii=op.index.get_indexer(a.trade)
    jj=op.columns.get_indexer(a.t)
    require((ii>=0).all() and (jj>=0).all(),"dates")
    for h in [1,2]:
        a["end"+str(h)]=pd.Series(op.index,index=op.index).shift(-h).reindex(a.trade).values
        a["r"+str(h)]=(op.shift(-h)/op-1).to_numpy()[ii,jj]
        require(a["r"+str(h)].isna().equals(a["end"+str(h)].isna()),"missing returns")
    return a,d

def measure(a,label):
    rows=[]; agg=[]
    for pool,v in [("all",a),("tech25",a[a.t.isin(UNIVERSE)])]:
        for h in [1,2]:
            subs=[]
            for dt,z in v.dropna(subset=["r"+str(h)]).groupby("trade"):
                if len(z)<3:continue
                ri=corr(rank(z.relative),rank(z["r"+str(h)]))
                if not np.isfinite(ri):continue
                rows.append(dict(pool=pool,h=h,trade=dt,names=len(z),rankIC=ri))
                subs.append(ri)
            if len(subs)>1:agg.append(dict(pool=pool,h=h,**icstats(subs,h)))
    pd.DataFrame(rows).to_csv(OUT/(label+"_monthly.csv"),index=False)
    table=pd.DataFrame(agg)
    table.to_csv(OUT/(label+"_metrics.csv"),index=False)
    print(table[["pool","h","n","mean","icir","annual","hacT"]].round(4).to_string(index=False))
    return table

def train():
    a,_=datasets(True)
    g=a.dropna(subset=["r1"])
    require((g.end1<=CUT).all(),"overlap")
    model=fit(g.relative,g.r1)
    model.update(last=g.end1.max(),signals=fingerprint(OUT/"signals.csv"),
                 plan=fingerprint(OUT.parents[1]/"PLAN.md"),code=fingerprint(OUT.parents[1]/"study.py"))
    f=OUT/"model.json"
    if f.exists():require(json.loads(f.read_bytes())==model,"use separate run for changes")
    else:f.write_text(json.dumps(model,allow_nan=False),encoding="utf8")
    measure(a,"train")

def allocate(frame):
    w=frame.copy()
    w["selected"]=w.relative.rank(pct=True,method="average")>.9
    w["universe"]=1/len(w)
    w["equal"]=w.selected/w.selected.sum()
    for k,n in [("inverse",1.),("ratio",w.forecast.where(w.forecast>0,0.))]:
        score=(n/w.vol).where(w.selected,0.)
        w[k]=score/score.sum() if score.sum()>0 else 0.
    return w

def holdings(p,w):
    reb=pd.to_datetime(w.index)+pd.Timedelta(hours=9,minutes=30)
    legs=[]
    for i,t in enumerate(reb):
        z=w.iloc[i].to_numpy(float)
        require((z>=0).all() and (np.isclose(z.sum(),1.) or z.sum()==0),"weights")
        end=reb[i+1] if i+1<len(reb) else p.index[-1]
        prices=p.loc[t:end,w.columns[z>0]]
        require(prices.index[0]==t and prices.index[-1]==end and np.isfinite(prices).all().all()
                and (prices>0).all().all(),"held quotes missing")
        rel=(prices/prices.iloc[0]).to_numpy()
        final=np.zeros_like(z)
        final[z>0]=z[z>0]*rel[-1]
        path=rel@z[z>0] if z.sum()>0 else np.ones(len(prices))
        legs.append((prices.index,z,path,final))
    return legs

def test():
    m=json.loads((OUT/"model.json").read_bytes())
    require(m["last"]<=CUT and m["signals"]==fingerprint(OUT/"signals.csv") and
            m["code"]==fingerprint(OUT.parents[1]/"study.py") and m["plan"]==fingerprint(OUT.parents[1]/"PLAN.md"),"lock mismatch")
    a,d=datasets(False)
    measure(a,"test")
    a["forecast"]=predict(a.relative,m)
    q=a.dropna(subset=["forecast","r1"])
    err=dict(n=len(q),missing=int(a.forecast.isna().sum()),meanPrediction=q.forecast.mean(),realized=q.r1.mean(),
             mse=((q.r1-q.forecast)**2).mean(),baselineMse=((q.r1-m["baseline"])**2).mean())
    print(err)
    (OUT/"error.json").write_text(json.dumps(err),encoding="utf8")
    b=pd.concat([allocate(g) for _,g in a.dropna(subset=["forecast"]).groupby("trade")])
    require(sorted(b.trade.unique())==sorted(d.trade.unique()),"missing rebalance")
    b.to_csv(OUT/"weights.csv",index=False)
    px=history(d,sorted(b.t.unique()))
    tables=[]; trades=[]; paths={}
    for k in ["universe","equal","inverse","ratio"]:
        w=b.pivot(index="trade",columns="t",values=k).fillna(0.)
        legs=holdings(px,w)
        for c in [0.,.001]:
            v,tx=run(legs,cost=c)
            paths[k+str(c)]=v
            trades.extend(dict(method=k,cost=c,**t) for t in tx)
            tables.append(dict(method=k,cost=c,avgCount=(w>0).sum(axis=1).mean(),maxWeight=w.max().max(),
                               turnover=np.mean([t["turnover"] for t in tx[1:]]),**stats(v)))
    tab=pd.DataFrame(tables)
    print(tab[["method","cost","avgCount","maxWeight","turnover","gain","cagr","dd"]].round(5).to_string(index=False))
    tab.to_csv(OUT/"performance.csv",index=False)
    pd.DataFrame(trades).to_csv(OUT/"trades.csv",index=False)
    pd.DataFrame(paths).to_csv(OUT/"nav.csv")

if __name__=="__main__":{"train":train,"test":test}[sys.argv[1]]()
