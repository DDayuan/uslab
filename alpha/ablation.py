"""A. Paired sample diagnostics of two existing 20-session models. No new expert layer."""
import pandas as pd
import numpy as np
from .tracks import frozen,arms,GROUPS,technical,features,REPORTS,BASE,tracks
from .evaluate import folds,fit,labels,portfolios,ic,summarize
from .factors import neutral
from .run import HERE

PRIOR=HERE/'track_results'/'20261227T045852030232Z'/'primary.csv'
SEEDS=(42,43,44,45,46)

def comparisons():
    price=list(BASE)
    return dict(price=price,plus_business=price+['quality','growth','marginChange'],
                plus_valuation=price+['earningsYield','fcfYield'],plus_all=price+REPORTS)

def seed_options(seed,deterministic):
    if deterministic:return dict(seed=seed,colsample_bytree=1.,subsample=1.,subsample_freq=0)
    return dict(seed=seed)

def prior_trend(p):
    # 120-day lookback ending yesterday. Disjoint 100-day and 20-day legs.
    close=p['close']
    older=close.shift(21)/close.shift(121)-1
    short=tracks(p)['reversal']
    return short&(older>0),short&(older<0)

def trend_check(p,u,out):
    names=['prior_up','prior_down']
    masks=prior_trend(p)
    op=p['open']
    rows=[]
    for h in (20,40):
        dates=op.loc['2024':'2025'].index[:-(h+5)]
        y=labels(op,h,2).loc[dates]
        if ((masks[0]|masks[1]).loc[dates]&y.isna()).any().any():raise ValueError('missing outcome')
        for measure,r in [('total',y),('industry_residual',neutral(y,u.industry))]:
            z=pd.DataFrame(index=dates)
            for k,mask in zip(names,masks):
                group=r.where(mask.loc[dates])
                z[k]=group.mean(axis=1)
                z[k+'_n']=group.count(axis=1)
            z['diff']=z.prior_up-z.prior_down
            z.to_csv(out/f'pullback_{measure}_{h}.csv')
            pairs=z.dropna()
            rows.append(dict(holding=h,measure=measure,days=len(pairs),
                prior_up=pairs.prior_up.mean(),prior_down=pairs.prior_down.mean(),spread=pairs['diff'].mean(),
                spread_2024=pairs.loc['2024','diff'].mean(),spread_2025=pairs.loc['2025','diff'].mean(),
                hac_t=summarize(z['diff'],h)['hac_t']))
    pd.DataFrame(rows).to_csv(out/'pullback.csv',index=False)

def study(out):
    p,u,financial,originals=frozen()
    trend_check(p,u,out)
    data={**features(p),**financial,**technical(p,u.industry),**originals}
    names,_=arms()
    common=np.logical_and.reduce([np.isfinite(data[k].values) for k in names if k not in REPORTS+['relative_return']])
    op=p['open']
    ix=op.index
    y=labels(op,20,2)
    days=np.flatnonzero(ix.year.isin([2024,2025]))[:-25]
    dt=ix[days]
    target=y.loc[dt]
    samples={k:np.stack([data[c].values for c in cols],axis=-1) for k,cols in comparisons().items()}
    rows=[]
    for bucket,elig in tracks(p).items():
        mask=common&elig.values
        if (target.isna()&mask[days]).any().any():raise ValueError('incomplete outcomes')
        for seed,ctrl in [*((s,False) for s in SEEDS),(42,True)]:
            scores={}
            for k,x in samples.items():
                a=op*np.nan
                for tr,va in folds(ix):
                    if tr[-1]+45>=va[0]:raise ValueError('purge')
                    a.iloc[va]=fit(x,y.values,tr,va,support=mask,research_options=seed_options(seed,ctrl))
                if not np.array_equal(a.loc[dt].notna().values,mask[days]):raise ValueError('different samples')
                scores[k]=a.loc[dt]
            sims,_,nav=portfolios(scores,op,days,20,2,u.industry,True,skip_sparse=True)
            if seed==42 and not ctrl:nav.to_csv(out/f'{bucket}_nav.csv')
            for row in sims:
                if row['cost']==0 or row['model']=='pool':continue
                k=row['model']
                series=ic(scores[k],target)
                rows.append(dict(track=bucket,seed=seed,no_sampling=ctrl,**row,**summarize(series,20),
                    ic_2024=series.loc['2024'].mean(),ic_2025=series.loc['2025'].mean(),
                    gain_2024=nav.loc['2024',k].iloc[-1]-1,
                    gain_2025=nav[k].iloc[-1]/nav.loc['2024',k].iloc[-1]-1))
    df=pd.DataFrame(rows)
    old=pd.read_csv(PRIOR)
    for r in df.query('seed==42 and not no_sampling').itertuples():
        if r.model not in ('price','plus_all'):continue
        ref=old[(old.track==r.track)&(old.model==('base' if r.model=='plus_all' else r.model))].iloc[0]
        if not all(np.isclose(ref[k],getattr(r,k),atol=1e-10,rtol=0) for k in ('cagr','rank_ic','net_ir','dd')):
            raise ValueError('prior results not reproduced')
    df.to_csv(out/'paired_runs.csv',index=False)
    stats=['cagr','net_ir','dd','rank_ic','gain_2024','gain_2025']
    controls=df[df.model=='price'].set_index(['track','seed','no_sampling'])[stats]
    paired=df.join(controls,on=['track','seed','no_sampling'],rsuffix='_ref')
    for k in stats:paired['delta_'+k]=paired[k]-paired[k+'_ref']
    paired.to_csv(out/'paired_differences.csv',index=False)
    summary=[]
    for (bucket,k),group in paired[~paired.no_sampling].groupby(['track','model']):
        r=dict(track=bucket,model=k,n=len(group))
        for metric in stats:
            x=group['delta_'+metric]
            r[metric+'_median']=group[metric].median()
            r[metric+'_delta_median']=x.median()
            r[metric+'_delta_min']=x.min()
            r[metric+'_delta_max']=x.max()
            r[metric+'_improved']=int((x<0 if metric=='dd' else x>0).sum())
        summary.append(r)
    pd.DataFrame(summary).to_csv(out/'stability.csv',index=False)
