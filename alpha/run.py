"""Frozen #006 ablation. Research only, without new data or model tuning."""
from datetime import datetime,timezone
import json
import sys
import numpy as np
import pandas as pd
import lightgbm
from .data import ROOT,DAY,IND,COVER,SOURCE,sha,members,load
from .factors import BASE,features,catalog,neutral,corr,GUIDE,PAPER
from .evaluate import PARAMS,ROUNDS,DELAYS,labels,folds,fit,ic,summarize,portfolios,period_end

HERE=ROOT/'alpha'
OUT=HERE/'output'
ARMS={'base':list(range(14)),'base_10':[*range(14),14],'base_60':[*range(14),15]}

def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2),encoding='utf8')

def decision(rows):
    a=rows.set_index('model')
    checks={}
    for ref in ('base','base_10'):
        for k in ('rank_ic','net_ir','dd'):
            x,y=a.loc['base_60',k],a.loc[ref,k]
            checks[ref+'_'+k]=bool(pd.notna(x) and pd.notna(y) and (x<=y if k=='dd' else x>y))
    return dict(checks=checks,improved=all(checks.values()),eligible=False,
                reason='historical cohort only, no PIT membership or blind sample')

def trial(root,pool):
    folder=root/pool
    folder.mkdir()
    u=pd.read_csv(root/(pool+'.csv'),index_col='t')
    p,audit=load(u)
    audit.to_csv(folder/'audit.csv',index=False)
    f=features(p)
    if tuple(f)!=(*BASE,'A006','A006L'):raise ValueError('wrong feature order')
    raw=np.stack([a.values for a in f.values()],axis=-1)
    ok=np.isfinite(raw).all(axis=2)
    raw[~ok]=np.nan
    op=p['open']
    ix=op.index
    diag=[]
    results=[]
    fold_log=[]
    for h in (20,40):
        target=labels(op,h,2)
        scores={k:f[k].where(ok) for k in ('A006','A006L')}
        for k in ARMS:scores[k]=op*np.nan
        for tr,va in folds(ix):
            for k,j in ARMS.items():
                scores[k].iloc[va]=fit(raw[:,:,j],target.values,tr,va)
            fold_log.append(dict(h=h,start=ix[tr[0]],end=ix[tr[-1]],last_exit=ix[tr[-1]+2+h],
                validation=ix[va[0]],through=ix[va[-1]],n=int((ok[tr]&target.iloc[tr].notna().values).sum())))
        for section,years in [('full',[2024,2025]),('partial',[2026])]:
            loc=np.flatnonzero(ix.year.isin(years))
            if len(loc)<h+5:raise ValueError('not enough data')
            days=loc[:-(h+5)]
            dt=ix[days]
            raw_scores={k:a.loc[dt] for k,a in scores.items()}
            if any(not a.notna().equals(raw_scores['A006'].notna()) for a in raw_scores.values()):
                raise ValueError('unmatched predictions')
            if raw_scores['A006'].count(axis=1).min()<=10:raise ValueError('insufficient breadth')
            outcomes={d:labels(op,h,d).loc[dt] for d in DELAYS}
            # Incomplete outcomes are never used to determine eligibility or portfolio weights.
            settled=np.logical_and.reduce([v.notna().values for v in outcomes.values()])
            if not settled[raw_scores['A006'].notna().values].all():
                raise ValueError('unverified outcome, cannot compare all delays')
            neutral_scores={k:neutral(a,u.industry) for k,a in raw_scores.items()}
            prefix=folder/f'{section}_{h}'
            for d,y in outcomes.items():
                detail=d==2
                rows,book,nav=portfolios(raw_scores,op,days,h,d,u.industry,detail)
                daily={}
                summary={}
                if detail:
                    book.to_csv(str(prefix)+'_positions.csv',index=False)
                    nav.to_csv(str(prefix)+'_nav.csv')
                    months=period_end(nav,'M')
                    ret=months/months.shift().fillna(1)-1
                    ret['lag_pool']=ret.base_60<ret.pool
                    ret['lag_base']=ret.base_60<ret.base
                    ret.to_csv(str(prefix)+'_months.csv')
                    by=book.groupby(['model','signal','industry']).weight.sum()
                    by.groupby(level=0).max().to_csv(str(prefix)+'_max_industry.csv')
                for k,a in raw_scores.items():
                    r=ic(a,y)
                    rn=ic(neutral_scores[k],neutral(y.where(a.notna()),u.industry))
                    daily[k]=r
                    daily[k+'_neutral']=rn
                    summary[k]={**summarize(r,h),**{'neutral_'+m:v for m,v in summarize(rn,h).items()}}
                    if detail:
                        second=None
                        if k in ('A006','A006L'):
                            b=-corr(op,p['second'],10 if k=='A006' else 60).loc[dt]
                            second=ic(b.where(a.notna()),y).mean()
                        cross=ic(a,raw_scores['A006']).mean()
                        diag.append(dict(section=section,h=h,model=k,auto5=ic(a,a.shift(5)).mean(),
                            corr_original=cross,abs_corr_original=ic(a,raw_scores['A006']).abs().mean(),
                            flag70=abs(cross)>=.7,second_volume_ic=second,
                            sample_n=int(a.count().sum()),mean_names=a.count(axis=1).mean()))
                for row in rows:
                    results.append(dict(section=section,h=h,d=d,ic_start=dt[0],ic_end=dt[-1],
                                        **row,**summary.get(row['model'],{})))
                if detail:
                    z=pd.DataFrame(daily)
                    z.to_csv(str(prefix)+'_daily_ic.csv')
                    annual=period_end(nav,'Y')
                    yearly=annual/annual.shift().fillna(1)-1
                    yearly['through']=annual.index
                    yearly.index=yearly.index.year
                    yearly.join(z.groupby(z.index.year).mean().add_suffix('_ic')).to_csv(str(prefix)+'_annual.csv')
                    pd.concat(raw_scores,axis=1).to_csv(str(prefix)+'_scores.csv.gz')
    pd.DataFrame(fold_log).to_csv(folder/'folds.csv',index=False)
    pd.DataFrame(diag).to_csv(folder/'diagnostics.csv',index=False)
    df=pd.DataFrame(results)
    df.to_csv(folder/'metrics.csv',index=False)
    main=df.query("section=='full' and d==2 and h==20 and cost==.001")
    print(pool,len(u),main[['model','rank_ic','icir','hac_t','periods','cagr','dd','net_ir']].round(4).to_string(index=False),flush=True)
    verdict=decision(main)
    save(folder/'verdict.json',verdict)
    return main

def main():
    now=datetime.now(timezone.utc)
    root=OUT/now.strftime('%Y%m%dT%H%M%S%fZ')
    root.mkdir(parents=True)
    print(root,flush=True)
    save(root/'registry.json',catalog())
    for pool in ('pilot','tech'):
        members(pool).to_csv(root/(pool+'.csv'))
    files=[*HERE.glob('*.py'),HERE/'RESEARCH38.md',IND,COVER,SOURCE,PAPER,GUIDE,ROOT/'cashroa/replay.py',
           ROOT/'discovery/collect.py',ROOT/'sessions.py',*root.glob('*')]
    locked={str(p.relative_to(ROOT)):sha(p) for p in files}
    save(root/'lock.json',dict(inputs=locked,asof=DAY,created=now.isoformat(),params=PARAMS,
        rounds=ROUNDS,models=ARMS,lightgbm=lightgbm.__version__,numpy=np.__version__,pandas=pd.__version__,
        python=sys.version,scope='historical_validation_only',candidate='A006L',rebalances=[20,40],
        delays=DELAYS,primary_delay=2,costs=[0,.001],train_gap=45,top=10))
    trial(root,'pilot')
    trial(root,'tech')
    if locked!={str(p.relative_to(ROOT)):sha(p) for p in files}:raise ValueError('input changed')
    save(root/'complete.json',{p.relative_to(root).as_posix():sha(p) for p in root.rglob('*') if p.is_file()})

if __name__=='__main__':main()
