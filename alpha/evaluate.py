"""Daily IC and non-overlapping buy/hold portfolios have different sampling clocks."""
import lightgbm as lgb
import numpy as np
import pandas as pd
from cashroa.replay import run,stats

PARAMS=dict(objective='regression',learning_rate=.03,max_depth=4,num_leaves=15,
            colsample_bytree=.7,subsample=.7,subsample_freq=1,lambda_l1=50.,lambda_l2=200.,
            seed=42,deterministic=True,force_col_wise=True,num_threads=2,verbosity=-1)
ROUNDS=100
DELAYS=(1,2,3,5)

def period_end(nav,freq):
    return nav.groupby(nav.index.to_period(freq)).tail(1)

def labels(p,h,d):
    return p.shift(-h-d)/p.shift(-d)-1

def folds(index):
    # Initial partial 2022 plus 2023 train, 2024 onward validate.
    for year in sorted(set(index.year))[2:]:
        valid=np.flatnonzero(index.year==year)
        yield np.arange(valid[0]-45),valid

def fit(x,y,train,valid,*,constraints=None,support=None,research_options=None,explain=None):
    a=x[train]
    b=y[train].copy()
    mask=(np.isfinite(a).all(axis=2) if support is None else support[train])&np.isfinite(b)
    df=pd.DataFrame(b).where(mask)
    z=df.sub(df.mean(axis=1),axis=0).div(df.std(axis=1,ddof=0),axis=0).values
    mask &= np.isfinite(z)
    ds=lgb.Dataset(a[mask],label=z[mask])
    params=PARAMS.copy()
    if research_options:
        if set(research_options)-{'seed','colsample_bytree','subsample','subsample_freq'}:
            raise ValueError('only sampling controls allowed')
        params.update(research_options)
    if constraints is not None:params['interaction_constraints']=constraints
    model=lgb.train(params,ds,num_boost_round=ROUNDS)
    v=x[valid]
    ok=np.isfinite(v).all(axis=2) if support is None else support[valid]
    out=np.full(ok.shape,np.nan)
    if ok.any():out[ok]=model.predict(v[ok],num_threads=2)
    if explain is not None and ok[-1].any():
        contributions=model.predict(v[-1,ok[-1]],pred_contrib=True,num_threads=2)
        if not np.allclose(contributions.sum(axis=1),out[-1,ok[-1]]):
            raise ValueError('inconsistent contributions')
        explain.update(zip(np.flatnonzero(ok[-1]),contributions))
    return out

def weights(row,n):
    a=row.to_numpy()
    v=a[np.isfinite(a)]
    if len(v)<n or n<1:
        raise ValueError('too few eligible names')
    cut=np.sort(v)[-n]
    return ((a>cut)+(a==cut)*((n-(a>cut).sum())/(a==cut).sum()))/n

def leg(p,w):
    a=p.to_numpy()[:,w>0]
    if not np.isfinite(a).all() or a.min()<=0 or not np.isclose(sum(w),1):
        raise ValueError('unverified holding price or invalid weights')
    path=a/a[0]
    end=w.copy()
    end[w>0]*=path[-1]
    return p.index,w,path@w[w>0],end

def ic(x,y):
    ok=x.notna()&y.notna()
    a,b=x.where(ok).rank(axis=1),y.where(ok).rank(axis=1)
    a=a.sub(a.mean(axis=1),axis=0)
    b=b.sub(b.mean(axis=1),axis=0)
    return (a*b).sum(axis=1)/np.sqrt((a*a).sum(axis=1)*(b*b).sum(axis=1))

def summarize(series,h):
    v=series.dropna().values
    n=len(v)
    mu=float(v.mean()) if n else None
    sd=v.std(ddof=1) if n>1 else 0
    # Bartlett kernel, retaining original time distances across missing dates.
    t=None
    if n>h and sd>0:
        e=(series-mu).fillna(0).values
        var=e@e+2*sum((1-j/h)*(e[j:]@e[:-j]) for j in range(1,h))
        if var>0:t=float(n*mu/np.sqrt(var))
    return dict(days=n,rank_ic=mu,icir=mu/sd if sd else None,hac_t=t,
                ic_hit=float(np.mean(v>0)) if n else None)

def portfolios(scores,p,days,h,d,groups,detail,*,skip_sparse=False):
    legs={name:[] for name in ['pool',*scores]}
    book=[]
    inactive=0
    for i in days[::h]:
        ds=p.index[i]
        path=p.iloc[i+d:i+d+h+1]
        if len(path)!=h+1:raise ValueError('unsettled')
        if skip_sparse and next(iter(scores.values())).loc[ds].count()<=10:
            # No active selection possible. Both strategy and matched pool sell
            # drifted holdings with normal costs and earn zero during this leg.
            inactive+=1
            for name in legs:
                zero=np.zeros(len(p.columns))
                legs[name].append((path.index,zero,np.ones(h+1),zero))
            continue
        for name in legs:
            r=scores.get(name,next(iter(scores.values()))).loc[ds]
            w=weights(r,int(r.count()) if name=='pool' else 10)
            legs[name].append(leg(path,w))
            if detail:
                for t,x in zip(r.index,w):
                    if x>0:
                        book.append(dict(signal=ds,entry=path.index[0],exit=path.index[-1],
                                         model=name,t=t,weight=x,industry=groups[t]))
    rows=[]
    navs={}
    for cost in (0.,.001):
        for name,path in legs.items():
            nav,tr=run(path,cost=cost)
            if name=='pool':base=nav
            active=(nav.pct_change()-base.pct_change()).dropna()
            if detail and cost:
                navs[name]=nav
            rows.append(dict(model=name,cost=cost,periods=len(path)-inactive,inactive=inactive,
                turnover=np.mean([a['turnover'] for a in tr]),
                net_ir=np.sqrt(252)*active.mean()/active.std() if active.std()>0 else None,
                **stats(nav)))
    return rows,pd.DataFrame(book),pd.DataFrame(navs)
