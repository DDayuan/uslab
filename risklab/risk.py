"""Industry/style factor covariance and risk attribution. No portfolio optimizer."""
import numpy as np
import pandas as pd
from audit import require
from cashroa.replay import portfolio
from fundamentals.replay import rank_rows
from .sources import ALL,NAMES,SYMBOLS

def exposure(px,d):
    a=px.loc[:d]
    start=d-pd.DateOffset(months=3)
    if start<a.index[0]:return None
    v=a.loc[a.index[a.index<=start][-1]:]
    r=v.pct_change().iloc[1:]
    industry=pd.Series([ALL[t][1] for t in NAMES],index=NAMES)
    counts=industry.value_counts()
    groups=sorted(counts[counts>=2].index)
    # Sum of fitted sector deviations across names is zero. Singletons have no group estimate.
    basis=groups[0]
    X=pd.DataFrame({"pool":np.ones(len(NAMES))},index=NAMES)
    for k in groups[1:]:
        X["sector_"+k]=(industry==k).astype(float)-(industry==basis)*(counts[k]/counts[basis])
    for name,c in [("momentum",v.iloc[-1]/v.iloc[0]-1),("vol",r.std()),
                   ("beta",r.cov()["SPY"]/r.SPY.var())]:
        z=c[NAMES]
        X[name]=(z-z.mean())/z.std()
    require(np.isfinite(X).all().all() and np.linalg.matrix_rank(X)==X.shape[1],"风险暴露不可识别")
    return X

def factor_series(px,signals):
    returns=px[NAMES].pct_change().iloc[1:]
    factors,residuals,exposures=[],[],{}
    for d,end in zip(signals,signals[1:]):
        X=exposure(px,d)
        if X is None:continue
        exposures[d]=X
        block=returns.loc[(returns.index>d)&(returns.index<=end)]
        # Per-day OLS across firms. Month-end exposures never use returns from the following block.
        fit=np.linalg.lstsq(X.to_numpy(),block.to_numpy().T,rcond=None)[0].T
        f=pd.DataFrame(fit,index=block.index,columns=X.columns)
        eps=block-f@X.T
        require(np.max(np.abs((eps@X).values))<1e-9,"回归复核失败")
        factors.append(f)
        residuals.append(eps)
    exposures[signals[-1]]=exposure(px,signals[-1])
    return pd.concat(factors),pd.concat(residuals),exposures,returns

def matrix(X,f,eps):
    F=f.cov()
    D=eps.var()
    C=X@F@X.T+np.diag(D)
    require(np.linalg.eigvalsh(C).min()>=-1e-12,"风险矩阵异常")
    return F,D,C

def attribution(X,F,D,C,w):
    v=float(w@C@w)
    z=X.T@w
    contrib=z*(F@z)/v
    by_stock=w*(C@w)/v
    shared=float(contrib.sum())
    unique=float((D*w*w).sum()/v)
    require(v>0 and np.isclose(shared+unique,1.) and np.isclose(by_stock.sum(),1.),"风险贡献加总异常")
    return dict(daily=np.sqrt(v),common=shared,specific=unique,pool=contrib.pool,
                industry=contrib.filter(like="sector_").sum(),style=contrib[["beta","momentum","vol"]].sum()),by_stock

def evaluate(px,frame):
    grouped={pd.Timestamp(d):g for d,g in frame.groupby("signal",sort=True)}
    signals=list(grouped)
    f,eps,exposures,ret=factor_series(px,signals)
    current,history,holdings,matrices=[],[],[],{}
    for i,d in enumerate(signals):
        if d not in exposures or d-pd.DateOffset(years=1)<f.index.min():continue
        X=exposures[d]
        g=grouped[d]
        choices={"equal25":{t:1/len(SYMBOLS) for t in SYMBOLS},
                 "top5":portfolio(rank_rows(g),5)}
        for look in [3,12]:
            mask=(f.index>d-pd.DateOffset(months=look))&(f.index<=d)
            F,D,C=matrix(X,f.loc[mask],eps.loc[mask])
            direct=ret.loc[f.index[mask]].cov()
            if i==len(signals)-1:
                matrices.update({f"factor_cov_{look}":F,f"daily_cov_{look}":C,
                                 f"specific_{look}":D.to_frame(name="variance"),"exposure":X})
            for name,alloc in choices.items():
                w=pd.Series(alloc).reindex(NAMES,fill_value=0.)
                stat,risk=attribution(X,F,D,C,w)
                base=np.sqrt(w@direct@w)
                record=dict(signal=str(d.date()),model=name,history=look,sampleDays=int(mask.sum()),
                            directDaily=base,**stat)
                if i==len(signals)-1:
                    current.append(record)
                    for t in alloc:
                        holdings.append(dict(signal=record["signal"],model=name,history=look,t=t,
                                     weight=w[t],totalRiskShare=risk[t],ownShare=D[t]*w[t]**2/stat["daily"]**2,
                                     group=ALL[t][1],dailyVol=np.sqrt(C.at[t,t])))
                    continue
                for h in [1,3]:
                    if i+h>=len(signals)-1:continue
                    a,b=g.trade.iloc[0],grouped[signals[i+h]].trade.iloc[0]
                    block=ret.loc[a:b].iloc[1:]
                    realized=(block@w).std()
                    # Static signal-date weights, independent of later rebalances.
                    curve=px.loc[a:b,NAMES].div(px.loc[a,NAMES])@w
                    history.append(dict(record,h=h,buy=a,exit=b,days=len(block),realizedDaily=realized,
                                  realizedDD=(1-curve/curve.cummax()).max(),error=abs(stat["daily"]-realized),
                                  directError=abs(base-realized)))
    check=pd.DataFrame(history)
    summary=check.groupby(["model","history","h"]).agg(windows=("error","size"),start=("buy","min"),
             end=("exit","max"),mae=("error","mean"),directMAE=("directError","mean"),
             predicted=("daily","mean"),actual=("realizedDaily","mean"),worstDD=("realizedDD","max")).reset_index()
    return dict(risk=pd.DataFrame(current),contribution=pd.DataFrame(holdings),evaluation=check,
                scores=summary,**{k:v.rename_axis("name").reset_index() for k,v in matrices.items()})
