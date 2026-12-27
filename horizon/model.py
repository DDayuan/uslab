"""Cross-sectional return forecasts with an expanding, fully matured training set."""
from collections import deque
import numpy as np
import pandas as pd
from audit import require
from fundamentals.data import COMPONENTS,METRICS
from fundamentals.replay import rank_rows
from cashroa.replay import portfolio,run,paths,stats

THREE=list(COMPONENTS)
FIVE=THREE+["cashChange","earningsChange"]
PRICE=["recent","prior2","vol"]
EIGHT=FIVE+PRICE
MODELS={"three":THREE,"five":FIVE,"price":PRICE,"eight":EIGHT}
START="2022-04-01"

def select(scores,n=5):
    z=np.asarray(scores)
    q=np.sort(z)[-n]
    w=(z>q).astype(float)
    w[z==q]=(n-w.sum())/(z==q).sum()
    return w/n

def split(frame,keys):
    common=frame.dropna(subset=keys).sort_values(["signal","t"]).copy()
    # Recompute features and the benchmark for the exact same investible names.
    ranks=common.groupby("signal")[keys].rank()
    scale=common.groupby("signal").t.transform("size")
    common[keys]=ranks.sub((scale+1)/2,axis=0).div(scale,axis=0)
    return common

def walk(frame,h,models,details=False):
    end,y=f"end{h}",f"y{h}"
    names=list(dict.fromkeys(k for cols in models.values() for k in cols))
    data=split(frame,names)
    idx={key:[names.index(k) for k in cols] for key,cols in models.items()}
    K=len(names)
    gram=np.zeros((K,K))
    cross=np.zeros(K)
    pending=deque()
    base_sum,count,cut=0.,0,None
    evaluations,forecasts,coeffs=[],[],[]
    for signal,g in data.groupby("signal",sort=True):
        # Release a complete historical target only AFTER its exit has occurred.
        while pending and pending[0][0]<=signal:
            cut,G,b,u=pending.popleft()
            gram+=G
            cross+=b
            base_sum+=u
            count+=1
        n=len(g)
        require(n>=5 and g[end].nunique()==1 and g.trade.nunique()==1,"可比股票池不足或时点冲突")
        X=g[names].to_numpy(float)
        out=g[end].iloc[0]
        trade=g.trade.iloc[0]
        complete=g[y].notna().all()
        require(complete or g[y].isna().all(),"部分结算")
        Y=g[y].to_numpy(float)
        u=Y.mean()
        excess=Y-u
        if trade>=START:
            require(count and cut<=signal<trade<out,"训练标签泄漏")
            base=base_sum/count
            info=dict(h=h,signal=signal,trade=trade,exit=out,knownThrough=cut,trainMonths=count,pool=n)
            pred={}
            for key,cols in idx.items():
                A=gram[np.ix_(cols,cols)]
                require(np.linalg.matrix_rank(A)==len(cols),"历史特征不可识别")
                beta=np.linalg.solve(A,cross[cols])
                pred[key]=X[:,cols]@beta
                if details:coeffs.append(dict(info,model=key,base=base,**dict(zip(models[key],beta))))
            if details:
                # Identical shortfall ordering to original study, on the matched universe.
                rows=rank_rows(g)
                raw={r["t"]:r["ratio"] for r in rows}
                order=sorted(set(raw.values()))
                pred["legacy"]=np.array([order.index(raw[t]) for t in g.t])
            yrank=pd.Series(Y).rank().to_numpy()
            for key,z in pred.items():
                w=select(z)
                legacy=key=="legacy"
                estimate=np.full(n,np.nan) if legacy else z+base
                if details:
                    for i,t in enumerate(g.t):
                        forecasts.append(dict(info,model=key,t=t,predicted=estimate[i],reference=base,
                                              alpha=None if legacy else z[i],actual=Y[i],universe=u,
                                              weight=w[i],score=z[i]))
                if complete:
                    evaluations.append(dict(info,model=key,
                        ic=np.corrcoef(pd.Series(z).rank().to_numpy(),yrank)[0,1],
                        top=w@Y,mean=u,spread=w@excess,
                        mae=np.abs(Y-estimate).mean(),naive=np.abs(Y-base).mean(),flat=np.abs(Y).mean(),
                        mse=np.mean((excess-z)**2) if not legacy else None,
                        nullMse=np.mean(excess**2),bias=(estimate-Y).mean()))
        if complete:
            pending.append((out,X.T@X/n,X.T@excess/n,u))
    return pd.DataFrame(evaluations),pd.DataFrame(forecasts),pd.DataFrame(coeffs)

def summary(monthly):
    rows=[]
    for phase,df in [("all",monthly),("late",monthly[monthly.trade>"2024-12-31"])]:
        for (clock,h,model),g in df.groupby(["clock","h","model"]):
            separate=[]
            until=""
            for a in g.sort_values("trade").itertuples():
                if a.trade>=until:
                    separate.append(a.spread)
                    until=a.exit
            rows.append(dict(clock=clock,h=h,phase=phase,model=model,windows=len(g),independent=len(separate),
                             independentSpread=np.mean(separate),ic=g.ic.mean(),spread=g.spread.mean(),
                             win=(g.spread>0).mean(),mean=g["mean"].mean(),top=g.top.mean(),
                             mae=g.mae.mean(),baseline=g.naive.mean(),flat=g.flat.mean(),
                             bias=g.bias.mean(),rmse=np.sqrt(g.mse.mean()),null=np.sqrt(g.nullMse.mean())))
    return pd.DataFrame(rows)

def rebalance(pred,px):
    # Every forecast horizon gets a one-month review. Never compound overlapping h-month returns.
    result=[]
    for (clock,h,model),g in pred[pred.trade<=str(px.index[-1].date())].groupby(["clock","h","model"]):
        groups=[(pd.Timestamp(d),v) for d,v in g.groupby("trade")]
        book={d:sorted([dict(t=t,ratio=z) for t,z in zip(v.t,v.score)],key=lambda r:r["ratio"],reverse=True)
              for d,v in groups}
        nav,trades=run(paths(px,book,5))
        seek=pd.Series(1.,index=nav.index)
        for i,(d,v) in enumerate(groups):
            stop=groups[i+1][0] if i+1<len(groups) else nav.index[-1]
            block=px.loc[d:stop,list(v.t)]
            seek.loc[d:stop]=seek.at[d]*(block/block.iloc[0]).mean(axis=1)
        result.append(dict(clock=clock,h=h,model=model,**stats(nav),matchedCagr=stats(seek)["cagr"],
                           matchedDD=stats(seek)["dd"],turn=sum(a["turnover"] for a in trades)))
    return pd.DataFrame(result)

def incremental(data):
    # Diagnostic only. When adding one variable, redo BOTH fits on its non-missing intersection.
    rows=[]
    for key in METRICS:
        if key in THREE:continue
        for clock,df in data.groupby("clock"):
            for h in (1,2,3):
                v,_,_=walk(df,h,{"without":THREE,"plus":THREE+[key]})
                a=v[v.model=="without"].set_index("signal")
                b=v[v.model=="plus"].set_index("signal")
                rows.append(dict(clock=clock,h=h,key=key,n=len(a),averageNames=a.pool.mean(),
                                 deltaIC=(b.ic-a.ic).mean(),deltaMAE=(b.mae-a.mae).mean(),
                                 deltaSpread=(b.spread-a.spread).mean(),
                                 deltaRMSE=np.sqrt(b.mse.mean())-np.sqrt(a.mse.mean())))
    return pd.DataFrame(rows)
