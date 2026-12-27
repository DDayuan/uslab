"""One locally generated expression at a time. Same purged folds on common support."""
import json,os,sys
from pathlib import Path
import hashlib
import numpy as np
import pandas as pd
from .data import ROOT,SOURCE,IND,COVER,load,members,sha
from .factors import features,BASE,neutral
from .language import evaluate,parse
from .run import HERE,save
from .evaluate import fit,folds,ic,portfolios,labels,summarize,PARAMS,ROUNDS

from .memory import FIELDS as LEAVES
from .signals import technical,align_reports,tracks
UNARY={'rank','abs','sign','neg'}
ROLLING={'ts_rank','decay_linear','delta','stddev','mean','ts_min','ts_max','delay'}
BINARY={'+','-','*','correlation'}

def compile_idea(expr):
    tree=parse(expr,LEAVES)
    leaves=[]
    def check(t,depth):
        if depth>9:raise ValueError('excessive depth')
        if isinstance(t,str):
            leaves.append(t)
            return
        if not isinstance(t,tuple) or t[0] not in UNARY|ROLLING|BINARY:
            raise ValueError('operator or scalar not allowed')
        for child in t[1:3 if t[0] in BINARY else 2]:check(child,depth+1)
    check(tree,0)
    if leaves.count('parent')!=1 or not 2<=len(leaves)<=5:
        raise ValueError('require one parent and contextual data')
    return tree

def context(p,groups=None,reports=None):
    return {**technical(p,groups),**{k.lower():v for k,v in (reports or {}).items()}}

def transform(expr,parent,p,groups=None,reports=None):
    out=evaluate(compile_idea(expr),dict(parent=parent,**context(p,groups,reports)))
    common=out.notna()&parent.notna()
    if not (out.nunique(axis=1)>1).any():raise ValueError('constant')
    a,b=[z.where(common).rank(axis=1) for z in (out,parent)]
    if a.equals(b) or a.equals((-parent.where(common)).rank(axis=1)):
        raise ValueError('duplicate or flipped ranking')
    return out

def assess(rows):
    checks={}
    for name in ('base','original'):
        ref,cand=rows[name],rows['evolved']
        for k in ('rank_ic','net_ir','dd'):
            a,b=cand[k],ref[k]
            checks[name+'_'+k]=bool(pd.notna(a) and pd.notna(b) and (a<=b if k=='dd' else a>b))
    return dict(checks=checks,improved=all(checks.values()),promoted=False)

def compare(p,groups,parent,child,h,folder,track=None):
    op=p['open']
    dates=op.index
    target=labels(op,h,2)
    f=features(p)
    data=np.stack([f[k].values for k in BASE]+[parent.values,child.values],axis=-1)
    valid=np.isfinite(data).all(axis=2)
    if track:valid&=tracks(p)[track].values
    data[~valid]=np.nan
    pred={'single_parent':parent.where(valid),'single_child':child.where(valid)}
    for name,last in [('base',[]),('original',[14]),('evolved',[15])]:
        frame=op*np.nan
        cols=[*range(14),*last]
        for tr,va in folds(dates):
            frame.iloc[va]=fit(data[:,:,cols],target.values,tr,va)
        pred[name]=frame
    days=np.flatnonzero(dates.year.isin([2024,2025]))[:-(h+5)]
    dt=dates[days]
    scores={k:x.loc[dt] for k,x in pred.items()}
    support=scores['single_parent'].notna()
    if any(not x.notna().equals(support) for x in scores.values()) or support.iloc[::h].sum(axis=1).max()<=10:
        raise ValueError('insufficient or unmatched breadth')
    results={}
    for d in (2,1,3,5):
        y=labels(op,h,d).loc[dt]
        if (support&y.isna()).any().any():raise ValueError('missing outcome')
        sim,book,nav=portfolios(scores,op,days,h,d,groups,d==2,skip_sparse=True)
        rows={}
        for row in sim:
            if not row['cost']:continue
            k=row['model']
            if k in scores:
                x=scores[k]
                stat=ic(x,y)
                row.update(**summarize(stat,h),neutral_ic=ic(neutral(x,groups),
                    neutral(y.where(support),groups)).mean(),corr_parent=ic(x,scores['single_parent']).mean(),
                    ic_2024=stat.loc['2024'].mean(),ic_2025=stat.loc['2025'].mean(),
                    auto5=ic(x,x.shift(5)).mean())
            rows[k]=row
        if d==2:
            nav.to_csv(folder/f'nav_{h}.csv')
            book.to_csv(folder/f'positions_{h}.csv',index=False)
        results[str(d)]=rows
    return results

def execute(folder,source):
    idea=json.loads((folder/'idea.json').read_bytes())
    if idea.get('audit'):raise ValueError('failed novelty review')
    record=json.loads((source/'complete.json').read_bytes())
    for k in ('registry.json','lock.json','tech.csv','tech.npz'):
        if sha(source/k)!=record[k]:raise RuntimeError('changed batch')
    lock=json.loads((source/'lock.json').read_bytes())
    for path in (SOURCE,IND,COVER):
        if sha(path)!=lock['inputs'][str(path.relative_to(ROOT))]:raise RuntimeError('changed inputs')
    parent=idea['parent']
    registry=json.loads((source/'registry.json').read_bytes())
    if parent not in {r['id'] for r in registry if r.get('engine')=='paper_dsl_v1'}:
        raise ValueError('unregistered parent')
    expr=idea['formula']
    tree=compile_idea(expr)
    uid='E'+hashlib.sha256((parent+repr(tree)).encode()).hexdigest()[:16]
    u=members('tech')
    p,_=load(u)
    # Only historical work through 2025 may be scored or passed to the loop.
    p={k:x.loc[:'2025'] for k,x in p.items()}
    with np.load(source/'tech.npz',allow_pickle=False) as db:
        if db['tickers'].tolist()!=list(u.index):raise RuntimeError('changed universe')
        a=pd.DataFrame(db[parent],index=pd.DatetimeIndex(db['dates']),columns=u.index).loc[:'2025']
    if not a.index.equals(p['open'].index):raise RuntimeError('changed sessions')
    panel=SOURCE.parent/'panel.csv'
    if sha(panel)!=json.loads(SOURCE.read_bytes())['panel']:raise RuntimeError('changed SEC archive')
    reports=align_reports(pd.read_csv(panel),p['open'].index,u.index)
    b=transform(expr,a,p,u.industry,reports)
    b.to_csv(folder/'child.csv.gz')
    report={str(h):compare(p,u.industry,a,b,h,folder,idea.get('track')) for h in (20,40)}
    save(folder/'metrics.json',report)
    main=report['20']['2']
    summary={k:{m:r[m] for m in ('rank_ic','net_ir','dd','periods','gain','hac_t')} for k,r in main.items() if k!='pool'}
    result=dict(id=uid,parent=parent,formula=expr,kind='evolved',source='local Qwen + RD-Agent',
        hypothesis=idea['hypothesis'],track=idea.get('track'),summary=summary,**assess(main),status='exploratory only',
        scope='2024-2025 historical validation',params=PARAMS,rounds=ROUNDS)
    save(folder/'result.json',result)

if __name__=='__main__':
    folder=Path(os.environ['ALPHA_REVIEW'])/sys.argv[1]
    source=Path(os.environ['ALPHA_SOURCE'])
    try:execute(folder,source)
    except ValueError as exc:
        save(folder/'result.json',dict(status='rejected',promoted=False,reason=str(exc)))
