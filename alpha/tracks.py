"""Predeclared reversal vs continuation experiments. Never emit trade instructions."""
from datetime import datetime,timezone
import json
import numpy as np
import pandas as pd
from .run import HERE,save
from .data import ROOT,IND,SOURCE,COVER,sha,load,members
from .signals import GROUPS,REPORTS,align_reports,technical,tracks
from .factors import BASE,features,neutral
from .evaluate import fit,folds,labels,portfolios,ic,summarize,PARAMS,ROUNDS,DELAYS

SOURCE_BATCH=HERE/'reproduction'/'20261226T143848638812Z'
PANEL=SOURCE.parent/'panel.csv'

def arms():
    core=list(BASE)
    base=core+REPORTS
    joint=base+sum(GROUPS.values(),[])
    names=joint+list(GROUPS)
    models={'price':(core,None),'base':(base,None),'originals':(base+list(GROUPS),None)}
    for key,group in GROUPS.items():
        models[key]=(base+group,None)
        models['raw_'+key]=(base+[key],None)
    # Keep same columns and seed. In separate, no tree path may combine two new families.
    models['separate']=(joint,[[joint.index(k) for k in base+group] for group in GROUPS.values()])
    models['joint']=(joint,None)
    return names,models

def frozen():
    u=members('tech')
    src=SOURCE_BATCH
    receipt=json.loads((src/'complete.json').read_bytes())
    for key in ('tech.npz','tech.csv','lock.json'):
        if sha(src/key)!=receipt[key]:raise ValueError(key)
    lock=json.loads((src/'lock.json').read_bytes())['inputs']
    for f in (IND,COVER,SOURCE):
        if sha(f)!=lock[str(f.relative_to(ROOT))]:raise ValueError(f)
    if sha(PANEL)!=json.loads(SOURCE.read_bytes())['panel']:raise ValueError('changed SEC panel')
    p,audit=load(u)
    p={k:v.loc[:'2025'] for k,v in p.items()}
    with np.load(src/'tech.npz',allow_pickle=False) as db:
        if db['tickers'].tolist()!=list(u.index):raise ValueError('universe')
        originals={k:pd.DataFrame(db[k],index=db['dates'],columns=u.index).loc[:'2025'] for k in GROUPS}
    if any(not f.index.equals(p['open'].index) for f in originals.values()):raise ValueError('calendar')
    financial=align_reports(pd.read_csv(PANEL),p['open'].index,u.index)
    return p,u,financial,originals

def score(data,dates,mask,op,h,models):
    runs={}
    y=labels(op,h,2)
    for name,(cols,constraints) in models.items():
        x=np.stack([data[k].to_numpy() for k in cols],axis=-1)
        frame=op*np.nan
        for tr,va in folds(dates):
            if tr[-1]+45>=va[0]:raise ValueError('purge')
            frame.iloc[va]=fit(x,y.to_numpy(),tr,va,constraints=constraints,support=mask)
        runs[name]=frame
    return runs

def compare(path,p,u,bucket,h,frame):
    op=p['open']
    days=np.flatnonzero(op.index.year.isin([2024,2025]))[:-(h+5)]
    dates=op.index[days]
    scores={k:x.loc[dates] for k,x in frame.items()}
    support=scores['base'].notna()
    if not all(x.notna().equals(support) for x in scores.values()):raise ValueError('unmatched samples')
    rows=[]
    prefix=path/f'{bucket}_{h}'
    support.sum(axis=1).to_csv(str(prefix)+'_breadth.csv')
    for d in DELAYS:
        y=labels(op,h,d).loc[dates]
        if (support&y.isna()).any().any():raise ValueError('unverified execution')
        sims,book,nav=portfolios(scores,op,days,h,d,u.industry,d==2,skip_sparse=True)
        metrics={}
        for k,x in scores.items():
            ri=ic(x,y)
            metrics[k]=dict(**summarize(ri,h),neutral_ic=ic(neutral(x,u.industry),
                neutral(y.where(support),u.industry)).mean(),
                ic_2024=ri.loc['2024'].mean(),ic_2025=ri.loc['2025'].mean())
        if d==2:
            book.to_csv(str(prefix)+'_positions.csv',index=False)
            nav.to_csv(str(prefix)+'_nav.csv')
        for sim in sims:
            rows.append(dict(track=bucket,h=h,delay=d,**sim,**metrics.get(sim['model'],{})))
    return rows

def main():
    path=HERE/'track_results'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path.mkdir(parents=True)
    print(path,flush=True)
    names,models=arms()
    files=[*HERE.glob('*.py'),SOURCE,IND,COVER,PANEL,SOURCE_BATCH/'complete.json',ROOT/'cashroa/replay.py']
    locked={str(f.relative_to(ROOT)):sha(f) for f in files}
    save(path/'lock.json',dict(inputs=locked,models=models,params=PARAMS,rounds=ROUNDS,
        split='sign of prior 20-session return through T-1',primary=[20,2,.001],scope='historical only',
        sparse='when <=10 eligible at signal, both arms in cash, count inactive separately'))
    p,u,financial,originals=frozen()
    data={**features(p),**financial,**technical(p,u.industry),**originals}
    dates=p['open'].index
    coverage=pd.DataFrame({k:data[k].notna().sum(axis=1) for k in names})
    coverage.to_csv(path/'coverage.csv')
    # Sparse accounting data and singleton peer returns remain missing for native tree handling.
    common=np.logical_and.reduce([np.isfinite(data[k].values) for k in names if k not in REPORTS+['relative_return']])
    rows=[]
    for bucket,mask in tracks(p).items():
        for h in (20,40):
            pred=score(data,dates,mask.values&common,p['open'],h,models)
            rows.extend(compare(path,p,u,bucket,h,pred))
            print(bucket,h,flush=True)
    if any(sha(f)!=locked[str(f.relative_to(ROOT))] for f in files):raise ValueError('input changed')
    metrics=pd.DataFrame(rows)
    metrics.to_csv(path/'metrics.csv',index=False)
    main=metrics.query('delay==2 and cost>0 and h==20')
    main.to_csv(path/'primary.csv',index=False)
    print(main[['track','model','periods','inactive','rank_ic','net_ir','dd','cagr']].round(4).to_string(index=False))
    save(path/'complete.json',{f.name:sha(f) for f in path.iterdir() if f.is_file()})
if __name__=='__main__':main()
