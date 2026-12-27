"""Independent monthly IC and decile validation. No live signal mutations."""
from pathlib import Path
from itertools import combinations
import argparse
import numpy as np
import pandas as pd
from feeds import read,save,digest
from audit import require,dates,checked
from risklab.sources import load,STORE,ARCHIVE,SYMBOLS
from fundamentals.data import METRICS,COMPONENTS
from cashroa.replay import run,stats
from sessions import next_session

HERE=Path(__file__).resolve().parent
FACT={**{k:v[1] for k,v in METRICS.items()},"recent":"近月收益","prior2":"此前两月收益","vol":"近月日波动"}
H=(1,2,3,6,12)

def opens(folder,ix):
    out={}
    for t in SYMBOLS:
        q=read(folder/f"{t}.yahoo.json")["chart"]["result"][0]
        a=pd.DataFrame(q["indicators"]["quote"][0],index=dates(q["timestamp"],"America/New_York"))
        a["adj"]=q["indicators"]["adjclose"][0]["adjclose"]
        require((a.index<ix[0]).sum()>=60,t+" 上市历史不足")
        y=checked(a[["open","high","low","close","adj","volume"]],ix,t)
        require(((y.open<=y.high+.005)&(y.open>=y.low-.005)&(y.high>y.low)).all(),t+" 开盘或交易区间待复核")
        out[t]=y.open*y.adj/y.close
    return pd.DataFrame(out)

def mad(a):
    v=np.asarray(a,float)
    m=np.median(v)
    width=3*1.4826*np.median(abs(v-m))
    return np.clip(v,m-width,m+width) if width>0 else v.copy()

def neutral(a,X):
    r=a-X@np.linalg.lstsq(X,a,rcond=None)[0]
    if len(a)-np.linalg.matrix_rank(X)<2 or np.linalg.norm(r)<=np.linalg.norm(a)*1e-12:return None
    z=(r-r.mean())/r.std(ddof=1)
    require(np.allclose(X.T@z,0,atol=1e-6),"中性化复核失败")
    return z

def corr(a,b):
    a=np.asarray(a)-np.mean(a)
    b=np.asarray(b)-np.mean(b)
    den=np.linalg.norm(a)*np.linalg.norm(b)
    return a@b/den if den>0 else np.nan

def rank(x):
    return pd.Series(x).rank().to_numpy()

def icstats(x,h):
    x=np.asarray(x,float)
    n=len(x)
    sd=x.std(ddof=1)
    ir=x.mean()/sd if sd>0 else np.nan
    c=x-x.mean()
    v=c@c+2*sum((1-j/h)*(c[j:]@c[:-j]) for j in range(1,min(h,n)))
    return dict(n=n,mean=x.mean(),sd=sd,icir=ir,annual=ir*np.sqrt(12/h),
                t=ir*np.sqrt(n/h),hacT=x.sum()/np.sqrt(v) if v>0 else np.nan,
                positive=(x>0).mean(),nonOverlapN=len(x[::h]),nonOverlapMean=x[::h].mean())

def panel(px,d,op,names=FACT):
    ic,obs=[],[]
    groups=[(s,g.set_index("t").copy()) for s,g in d[d.trade.notna()].groupby("signal")]
    trades=[g.trade.iloc[0] for _,g in groups]
    for i,(s,g) in enumerate(groups):
        buy=trades[i]
        require(next_session(s)==buy and (g.filed.isna()|(g.filed<s)).all(),"时点异常")
        if i:
            prev=groups[i-1][0]
            g["recent"]=px.loc[s]/px.loc[prev]-1
            g["vol"]=px.loc[prev:s].pct_change().iloc[1:].std()
            if i>=3:g["prior2"]=px.loc[prev]/px.loc[groups[i-3][0]]-1
        for k in names:
            if k not in g:continue
            v=g.dropna(subset=[k,"capital","group"])
            v=v[v.capital>0]
            v=v[v.groupby("group").capital.transform("size")>1]
            if len(v)<3:continue
            a=v[k].to_numpy(float)
            b=mad(a)
            industry=pd.get_dummies(v.group,dtype=float).values
            X=np.column_stack([industry,np.log(v.capital)])
            z=neutral(b,X)
            if z is None:continue
            base={"raw":a,"mad":b,"industry":neutral(b,industry),"neutral":z}
            if k not in COMPONENTS:
                mask=v[list(COMPONENTS)].notna().all(axis=1).to_numpy()
                if mask.sum()>2:
                    U=X[mask]
                    old=np.column_stack([mad(v.loc[mask,j]) for j in COMPONENTS])
                    for col in range(old.shape[1]):
                        scale=old[:,col].std()
                        if scale>0:old[:,col]=(old[:,col]-old[:,col].mean())/scale
                    for name,D in [("matched",U),("increment",np.column_stack([U,old]))]:
                        r=neutral(mad(a[mask]),D)
                        if r is not None:
                            val=np.full(len(v),np.nan)
                            val[mask]=r
                            base[name]=val
            if len(v)>=10:
                # Midrank bins, never split identical values by ticker.
                bins=np.floor((rank(z)-.5)*10/len(z)).astype(int)+1
                for t,raw,clip,score,dec in zip(v.index,a,b,z,bins):
                    obs.append(dict(signal=s,buy=buy,key=k,t=t,raw=raw,clipped=clip,z=score,decile=dec))
            for h in H:
                if i+h>=len(groups):continue
                end=trades[i+h]
                y=(op.loc[end,v.index]/op.loc[buy,v.index]-1).values
                for stage,w in base.items():
                    if w is None:continue
                    ix=np.isfinite(w)
                    ic.append(dict(key=k,h=h,stage=stage,signal=s,buy=buy,exit=end,names=int(ix.sum()),
                                   ic=corr(w[ix],y[ix]),rankIC=corr(rank(w[ix]),rank(y[ix]))))
    return pd.DataFrame(ic),pd.DataFrame(obs)

def summary(df,names=FACT):
    res=[]
    for (k,h,stage),g in df.groupby(["key","h","stage"]):
        for q in ["ic","rankIC"]:
            x=g.dropna(subset=[q]).sort_values("buy")
            if len(x)<2:continue
            res.append(dict(key=k,label=names[k],h=h,stage=stage,metric=q,avgNames=x.names.mean(),
                            first=x.buy.iloc[0],last=x.exit.iloc[-1],**icstats(x[q],h)))
    return pd.DataFrame(res)

def book(op,dateset,W,cost):
    legs=[]
    for i,start in enumerate(dateset):
        p=op.loc[start:dateset[i+1] if i+1<len(dateset) else op.index[-1]].values
        rel=p/p[0]
        w=W[i]
        legs.append((op.loc[start:dateset[i+1] if i+1<len(dateset) else op.index[-1]].index,w,rel@w,rel[-1]*w))
    return run(legs,cost=cost)

def portfolios(op,obs,cost,names=FACT):
    rows,curves,orders=[],[],[]
    for k,g in obs.groupby("key"):
        pivot=g.pivot(index="buy",columns="t",values="decile").reindex(columns=op.columns)
        dateset=pivot.index
        d=pivot.values
        require(all(pd.Period(s,"M")==pd.Period(dateset[0],"M")+i for i,s in enumerate(dateset)),k+" 调仓缺月")
        weights=[]
        for n in range(11):
            mask=np.isfinite(d) if n==0 else d==n
            require((mask.sum(axis=1)>0).all(),k+" 分组为空")
            weights.append(mask/mask.sum(axis=1)[:,None])
        gross=[book(op,dateset,w,0.)[0] for w in weights]
        bench=gross[0]
        net,tx=book(op,dateset,weights[10],cost)
        for x in tx:orders.append(dict(key=k,**x))
        path=pd.DataFrame({f"G{i}":u for i,u in enumerate(gross[1:],1)})
        daily=path.pct_change().fillna(0)
        br=bench.pct_change().fillna(0)
        active=daily.sub(br,axis=0)
        path=active.cumsum()
        path["spread"]=(daily.G10-daily.G1).cumsum()
        path["net"]=net
        path["benchmark"]=bench
        path["key"]=k
        curves.append(path.rename_axis("date").reset_index())
        excess=active.mean()*252
        spread=excess.G10-excess.G1
        r=net.pct_change().fillna(net.iloc[0]-1)
        e=r-br
        rows.append(dict(key=k,label=names[k],**excess.to_dict(),mono=corr(np.arange(10),rank(excess)),
                         spread=spread,longShare=excess.G10/spread if spread!=0 else None,
                         grossCagr=stats(gross[10])["cagr"],annualReturn=r.mean()*252,
                         annualExcess=e.mean()*252,annualVol=r.std()*np.sqrt(252),
                         sharpe0=r.mean()/r.std()*np.sqrt(252),IR=e.mean()/e.std()*np.sqrt(252),
                         meanTraded=np.mean([x["turnover"] for x in tx[1:]]),**stats(net)))
    return pd.DataFrame(rows),pd.concat(curves),pd.DataFrame(orders)

def duplicates(obs,ic,nav,names=FACT):
    frames=[]
    for _,v in obs.groupby("signal"):
        frames.append(v.pivot(index="t",columns="key",values="z").corr(method="spearman"))
    avg=pd.concat(frames).groupby(level=0).mean().reindex(index=list(names),columns=list(names))
    z=nav.pivot(index="date",columns="key",values="G10").diff().corr().reindex(index=list(names),columns=list(names))
    result=[]
    for h in H:
        u=ic[(ic.stage=="neutral")&(ic.h==h)].pivot(index="signal",columns="key",values="rankIC").corr().reindex(index=list(names),columns=list(names))
        for k,j in combinations(names,2):
            result.append(dict(key=k,other=j,h=h,ranks=avg.at[k,j],ic=u.at[k,j],dailyExcess=z.at[k,j]))
    return pd.DataFrame(result)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--batch",default="20261219T120508111705")
    args=p.parse_args()
    require(args.batch.replace("T","").isdigit(),"batch")
    root=STORE/args.batch
    from .api import build_metrics
    from .view import render
    data,m,status=build_metrics(batch=args.batch)
    s,g=data["summary"],data["groups"]
    out=HERE/"output"/args.batch
    out.mkdir(parents=True,exist_ok=True)
    for k,x in data.items():x.to_csv(out/(k+".csv"),index=False,encoding="utf-8-sig")
    render(data,out)
    save(out/"manifest.json",dict(close=m["session"],status=status,oneWay=.001,inputs={p.name:digest((p/"manifest.json").read_bytes()) for p in (ARCHIVE,root)},code={p.name:digest(p.read_bytes()) for p in HERE.glob("*.py")},outputs={k:digest((out/(k+".csv")).read_bytes()) for k in data}))
    a=s.query("stage=='neutral' and metric=='rankIC' and h<=2")
    print(a.groupby("h").agg(count=("key","size"),maxT=("hacT",lambda v:v.abs().max())))
    print(a[a.key.isin(["growth","value","quality","recent"])][["key","h","n","mean","icir","annual","t","hacT","positive"]].round(4).to_string(index=False))
    print(g[g.key.isin(["growth","value","quality","recent"])][["key","mono","annualExcess","sharpe0","dd"]].round(4).to_string(index=False))

if __name__=="__main__":main()
