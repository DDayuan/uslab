"""One frozen reproduction batch. All 38 diagnostics reported, no optimization or promotion."""
from datetime import datetime,timezone
import numpy as np
import pandas as pd
from .data import SOURCE,COVER,IND,ROOT,load,members,sha
from .library import library
from .factors import catalog,neutral,PAPER,GUIDE
from .evaluate import labels,ic,summarize,portfolios
from .run import HERE,save

def diagnostics(scores,op,groups,h):
    days=np.flatnonzero(op.index.year.isin([2024,2025]))[:-(h+5)]
    dates=op.index[days]
    y=labels(op,h,2).loc[dates]
    rows=[]
    for name,v in scores.items():
        x=v.loc[dates]
        if (x.notna()&y.isna()).any().any():raise ValueError('unverified outcomes')
        series=ic(x,y)
        within=ic(neutral(x,groups),neutral(y.where(x.notna()),groups))
        row=dict(id=name,h=h,**summarize(series,h),neutral_ic=within.mean(),neutral_days=within.count(),
                 ic_2024=series[series.index.year==2024].mean(),ic_2025=series[series.index.year==2025].mean(),
                 start=dates[0],end=dates[-1],n=int(x.count().sum()),mean_names=x.count(axis=1).mean(),
                 coverage=x.count().sum()/x.size,auto5=ic(x,x.shift(5)).mean(),
                 constant_days=int(x.nunique(axis=1).eq(1).sum()),unique_median=x.nunique(axis=1).median())
        if x.iloc[::h].count(axis=1).min()>10:
            sims,_,_=portfolios({name:x},op,days,h,2,groups,False)
            pool,test=[a for a in sims if a['cost']==.001]
            row.update(periods=test['periods'],entry=test['start'],exit=test['end'],net_gain=test['gain'],
                       pool_gain=pool['gain'],net_ir=test['net_ir'],dd=test['dd'],pool_dd=pool['dd'],
                       turnover=test['turnover'],cagr=test['cagr'],benchmark_cagr=pool['cagr'])
        rows.append(row)
    return rows

def main():
    dest=HERE/'reproduction'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    dest.mkdir(parents=True)
    print(dest,flush=True)
    records=catalog()
    files=[*HERE.glob('*.py'),HERE/'RESEARCH38.md',PAPER,GUIDE,SOURCE,COVER,IND,
           ROOT/'cashroa/replay.py',ROOT/'discovery/collect.py',ROOT/'sessions.py']
    inputs={str(f.relative_to(ROOT)):sha(f) for f in files}
    pools={name:members(name) for name in ('pilot','tech')}
    for name,u in pools.items():u.to_csv(dest/(name+'.csv'))
    save(dest/'lock.json',dict(inputs=inputs,scope='historical diagnostics only',delay=2,h=[20,40],
        years=[2024,2025],top=10,one_way_cost=.001,automatic_selection=False))
    for name,u in pools.items():
        p,audit=load(u,with_scale=True)
        audit.to_csv(dest/(name+'_audit.csv'),index=False)
        scores=library(p)
        if len(scores)!=38 or any(not x.index.equals(p['open'].index) or not x.notna().any().any()
                                 or np.isinf(x.values).any() for x in scores.values()):
            raise ValueError('panel integrity')
        np.savez_compressed(dest/(name+'.npz'),dates=p['open'].index.values,tickers=np.asarray(u.index,dtype=str),
                            **{k:x.values for k,x in scores.items()})
        metrics=pd.DataFrame([row for h in [20,40] for row in diagnostics(scores,p['open'],u.industry,h)])
        metrics.to_csv(dest/(name+'_metrics.csv'),index=False)
        print(name,metrics.shape,metrics.groupby('h')[['days','coverage','periods']].min(),flush=True)
        for item in records:
            if item['id'] in scores:
                item.setdefault('results',{})[name]=dict(file=name+'_metrics.csv',factor=item['id'],
                    observations=int(scores[item['id']].count().sum()),status='historical_only')
    if inputs!={str(f.relative_to(ROOT)):sha(f) for f in files}:raise ValueError('changed inputs')
    save(dest/'registry.json',records)
    save(dest/'complete.json',{f.name:sha(f) for f in dest.iterdir() if f.is_file()})

if __name__=='__main__':main()
