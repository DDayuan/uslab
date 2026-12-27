"""Nonlinear rank experiment kept separate from the risk forecasts."""
import numpy as np
import pandas as pd
from audit import require
from cashroa.replay import paths,run,stats,portfolio
from fundamentals.replay import rank_rows
from horizon.model import EIGHT,THREE,split,select
from .sources import SYMBOLS

def design(g):
    x=g[EIGHT].to_numpy()
    i,j=np.triu_indices(x.shape[1])
    products=x[:,i]*x[:,j]
    return {"linear3":g[THREE].to_numpy(),"linear8":x,
            "quadratic8":np.column_stack((x,products-products.mean(axis=0)))}

def study(px,frame):
    df=frame.copy()
    signals=sorted(df.signal.unique())
    calendar={d:(v if pd.notna(v) else None) for d,v in zip(df.signal,df.trade)}
    for i,d in enumerate(signals):
        if i<3:continue
        r=px.loc[signals[i-1]:d,SYMBOLS].pct_change().iloc[1:]
        for k,a in [("recent",px.loc[d]/px.loc[signals[i-1]]-1),
                    ("prior2",px.loc[signals[i-1]]/px.loc[signals[i-3]]-1),("vol",r.std())]:
            ix=df.signal==d
            df.loc[ix,k]=df.loc[ix,"t"].map(a)
    data=split(df,EIGHT)
    fits=[]
    result=[]
    audit=[]
    books={k:{} for k in ("legacy","linear3","linear8","quadratic8","equal")}
    for i,d in enumerate(signals):
        if i<3:continue
        g=data[data.signal==d]
        start=calendar[d]
        end=calendar[signals[i+3]] if i+3<len(signals) else None
        n=len(g)
        require(n>=5 and (start is None or start>d),"排名样本或执行时点异常")
        X=design(g)
        eligible=[item for item in fits if item[0]<=d]
        if d>="2024-12-31":
            pred={}
            for model in X:
                A=np.vstack([item[1][model] for item in eligible])
                b=np.concatenate([item[2] for item in eligible])
                coef,_,rank,_=np.linalg.lstsq(A,b,rcond=None)
                require(rank==A.shape[1],"排名模型不可识别")
                pred[model]=X[model]@coef
            rows=rank_rows(g)
            ratios={r["t"]:r["ratio"] for r in rows}
            order=sorted(set(ratios.values()))
            pred["legacy"]=np.array([order.index(ratios[t]) for t in g.t])
            pred["equal"]=np.zeros(n)
            for k,z in pred.items():
                if start is not None:
                    books[k][pd.Timestamp(start)]=sorted([dict(t=t,ratio=s) for t,s in zip(g.t,z)],
                                                         key=lambda r:r["ratio"],reverse=True)
                w=select(z)
                for t,s,weight in zip(g.t,z,w):
                    audit.append(dict(signal=d,trade=start,exit=end,through=eligible[-1][0],months=len(eligible),
                                      model=k,t=t,score=s,weight=weight))
        if end is None:continue
        y=(px.loc[end,g.t.tolist()]/px.loc[start,g.t.tolist()]-1).to_numpy()
        ranks=pd.Series(y).rank().to_numpy()
        target=(ranks-ranks.mean())/n
        if d>="2024-12-31":
            for k,z in pred.items():
                result.append(dict(signal=d,trade=start,exit=end,model=k,n=n,
                                   ic=np.corrcoef(pd.Series(z).rank(),ranks)[0,1] if k!="equal" else None,
                                   top=select(z)@y,matched=y.mean(),spread=select(z)@y-y.mean()))
        fits.append((end,{k:x/np.sqrt(n) for k,x in X.items()},target/np.sqrt(n)))
    out=pd.DataFrame(result)
    summaries=[]
    for k,book in books.items():
        curve,trades=run(paths(px,book,5))
        g=out[out.model==k].sort_values("trade")
        summaries.append(dict(model=k,windows=len(g),ic=g.ic.mean(),spread=g.spread.mean(),
                              wins=int((g.spread>0).sum()) if k!="equal" else None,
                              turn=sum(trade["turnover"] for trade in trades),**stats(curve)))
    return dict(rank_months=out,rank_summary=pd.DataFrame(summaries),rank_holdings=pd.DataFrame(audit))
