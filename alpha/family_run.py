"""Run one locked offline experiment, with discovery isolated from both holdouts."""
import argparse
import json
import sys
from importlib.metadata import version
import numpy as np
import pandas as pd

from .data import ROOT,sha
from .diagnostics import (measure,diagnose,classify,quadrants,H,COST,DISCOVERY_END)
from .evaluate import DELAYS,PARAMS,ROUNDS,labels,ic
from .family_inputs import load_panel,DAY,PINS
from .joint_model import predict,support
from .evolve_family import materialize,propose
from .families import FAMILY_COLS

BATCH=ROOT/'alpha/output/families/pe-momentum-01'
PERIODS={'discovery':('2024-01-01',DISCOVERY_END),
         'internal':('2025-07-01','2025-12-31'),'final':('2026-01-01',DAY)}
PRICE='price_14'
B='constrained_4family'
C='interaction'
E='evolved_4family'
LEGACY='legacy_dual'
CORE=[LEGACY,PRICE,'unconstrained_4family',B,C]
SEEDS=tuple(range(42,47))
CHECKS=['rank_ic','net_ir','dd','tail_loss_rate_15pct']


def clean(obj):
    if isinstance(obj,dict):return {str(k):clean(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple)):return [clean(v) for v in obj]
    if isinstance(obj,np.generic):return clean(obj.item())
    if isinstance(obj,float) and not np.isfinite(obj):return None
    return obj


def write(path,obj):
    with path.open('x',encoding='utf8') as f:
        json.dump(clean(obj),f,ensure_ascii=False,allow_nan=False,indent=2)


def read(path):
    return json.loads(path.read_bytes())


def configuration():
    dependencies=['alpha/'+k+'.py' for k in (
        'data','signals','factors','evaluate','family_inputs','families','joint_model',
        'diagnostics','evolve_family','language','mining','family_run')]
    dependencies+=['audit.py','feeds.py','sessions.py','cashroa/filings.py','cashroa/replay.py',
                   'events/collect.py','events/panel.py','events/run_qwen.py','tech/facts.py',
                   'factorlab/data.py','fundamentals/data.py','forward/actuals.py',
                   'discovery/panel.py','discovery/collect.py']
    return clean(dict(code={k:sha(ROOT/k) for k in dependencies},
        pins={p.relative_to(ROOT).as_posix():v for p,v in PINS.items()},
        packages={k:version(k) for k in ['lightgbm','pandas','numpy','exchange_calendars']},
        python=sys.version,periods=PERIODS,seeds=SEEDS,control='42 without subsampling',
        params=PARAMS,rounds=ROUNDS,cost=COST,horizon=H,delays=DELAYS,primary=2,
        columns=FAMILY_COLS,checks=CHECKS,promoted=False))


def reserve(batch,name,lock):
    folder=batch/name
    folder.mkdir(parents=True,exist_ok=False)
    write(folder/'lock.json',lock)
    return folder


def contents(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*'))
            if p.is_file() and p!=folder/'complete.json'}


def seal(folder):
    write(folder/'complete.json',contents(folder))


def verify(folder):
    if read(folder/'complete.json')!=contents(folder):
        raise ValueError('modified or incomplete stage '+folder.name)
    return sha(folder/'complete.json')


def signals(index,stage):
    start,end=PERIODS[stage]
    if index[-1]!=pd.Timestamp(end):raise ValueError('wrong stage boundary')
    days=np.flatnonzero(index>=pd.Timestamp(start))[:-(H+max(DELAYS))]
    if not len(days):raise ValueError('no settled days')
    return days


def review(metrics,candidates):
    paired={}
    passed=[]
    primary=metrics.loc[(metrics.delay==2)&(~metrics.control)]
    for name in candidates:
        if name not in (B,C,E):raise ValueError('unregistered candidate')
        paired[name]={}
        for parent in ([PRICE] if name==B else [PRICE,B]):
            def get(k):
                f=primary[primary.model==k].set_index('seed')
                if not f.index.is_unique:raise ValueError('duplicate seed')
                return f.reindex(SEEDS)[CHECKS].astype(float)
            diff=get(name)-get(parent)
            ok=np.isfinite(diff.values).all()
            medians=diff.median(skipna=False)
            passed_pair=bool(ok and medians.rank_ic>0 and medians.net_ir>0
                             and medians.dd<=0 and medians.tail_loss_rate_15pct<=0)
            paired[name][parent]=dict(passed=passed_pair,median=medians.to_dict(),
                                      deltas=diff.to_dict(orient='index'))
        if all(row['passed'] for row in paired[name].values()):passed.append(name)
    return clean(dict(paired=paired,passed=passed,promoted=False))


def prefix_hash(p,data,through):
    # Detect a revision to ANY historical feature on extending the boundary.
    import hashlib
    digest=hashlib.sha256()
    for k,frame in sorted({**p,**data}.items()):
        f=frame.loc[:through]
        digest.update(str((k,list(f.columns))).encode())
        digest.update(pd.util.hash_pandas_object(f,index=True).values.tobytes())
    return digest.hexdigest()


def _run_models(folder,stage,inputs,models,record):
    p,u,data,proof=inputs
    op=p['open']
    days=signals(op.index,stage)
    mask=support(p,data)
    proof['prefix']=prefix_hash(p,data,PERIODS[stage][1])
    proof['n_signals']=len(days)
    proof['support']=int(mask.iloc[days].values.sum())
    write(folder/'sources.json',proof)
    if C in models:
        quadrants(data,mask,op,u.industry,days).to_csv(folder/'quadrants.csv',index=False)
    extra=None
    if E in models:
        extra=dict(family=record['family'],replace=record['replace'],
                   values=materialize(record,data,mask))
    rows=[]
    years=[]
    books=[]
    curves=[]
    evidence=[]
    for name in models:
        print(stage,name,flush=True)
        for seed,control in [*((i,False) for i in SEEDS),(42,True)]:
            score,parts,audit=predict(p,data,name,seed,control,days,extra if name==E else None)
            tag=dict(model=name,seed=seed,control=control)
            evidence.append(dict(**tag,audit=audit))
            by_delay=[]
            if seed==42 and not control:
                panel=pd.concat({k:v.iloc[days] for k,v in dict(score=score,**parts).items()},axis=1)
                panel.to_csv(folder/(name+'.csv.gz'),compression={'method':'gzip','mtime':0})
            for delay in DELAYS:
                m,h,nav,annual=measure(score,op,days,u.industry,delay,mask,legacy=name==LEGACY)
                if name==LEGACY:
                    m['reversal_rank_ic']=ic(parts['reversal'].iloc[days],
                                               labels(op,H,delay).iloc[days]).mean()
                rows.append(dict(**tag,**m))
                by_delay.append(m)
                years.extend(dict(**tag,delay=delay,**a) for a in annual)
                if delay==2:
                    held,year=h,annual
                    books.append(h.assign(**tag))
                curves.append(nav.assign(**tag,delay=delay))
            if stage=='discovery' and name==B and seed==42 and not control:
                write(folder/'diagnosis.json',diagnose(parts,data,op,days,held,by_delay,year))
                classify(held).to_csv(folder/'cases.csv',index=False)
    pd.concat(books,ignore_index=True).to_csv(folder/'positions.csv',index=False)
    pd.concat(curves).to_csv(folder/'curves.csv',index_label='session')
    pd.DataFrame(years).to_csv(folder/'years.csv',index=False)
    write(folder/'audit.json',evidence)
    metrics=pd.DataFrame(rows)
    metrics.to_csv(folder/'metrics.csv',index=False)
    print(metrics.query('delay==2 and not control').groupby('model')[
        ['periods','rank_ic','net_ir','cagr','dd','tail_loss_rate_15pct']].median().round(4).to_string(),flush=True)
    return metrics


def evaluate_stage(batch,stage,models,record=None,candidates=()):
    previous={'internal':'discovery','final':'internal'}.get(stage)
    config=configuration()
    prior={}
    if previous:
        for key in ['discovery','proposal']+(['internal'] if stage=='final' else []):
            prior[key]=verify(batch/key)
            if read(batch/key/'lock.json')['config']!=config:raise ValueError('changed config')
        if record!=read(batch/'proposal/result.json')['proposal']:raise ValueError('changed formula')
        eligible=[B,C]+([E] if record['accepted'] else [])
        if read(batch/'proposal/lock.json')['discovery']!=prior['discovery']:
            raise ValueError('changed discovery record')
        if stage=='final':
            if read(batch/'internal/lock.json')['prior']!={k:prior[k] for k in ('discovery','proposal')}:
                raise ValueError('changed prior evidence')
            eligible=read(batch/'internal/result.json')['passed']
        if (not eligible or list(candidates)!=eligible or
            list(models)!=CORE[:4]+[k for k in eligible if k!=B]):
            raise ValueError('unqualified model roster')
    path=reserve(batch,stage,dict(models=models,config=config,prior=prior,candidates=list(candidates),
                                 proposal=record))
    inputs=load_panel(PERIODS[stage][1])
    if previous:
        source=read(batch/previous/'sources.json')
        if prefix_hash(inputs[0],inputs[2],PERIODS[previous][1])!=source['prefix']:
            raise ValueError('historical prices or features changed on extension')
    metrics=_run_models(path,stage,inputs,models,record)
    result=review(metrics,candidates)
    write(path/'result.json',result)
    if configuration()!=config:raise ValueError('code changed while running')
    seal(path)
    return result


def proposal(batch):
    digest=verify(batch/'discovery')
    config=configuration()
    if read(batch/'discovery/lock.json')['config']!=config:raise ValueError('changed config')
    path=reserve(batch,'proposal',dict(config=config,discovery=digest))
    inputs=load_panel(DISCOVERY_END)
    p,_,data,_=inputs
    if prefix_hash(p,data,DISCOVERY_END)!=read(batch/'discovery/sources.json')['prefix']:
        raise ValueError('modified discovery features')
    record=propose(read(batch/'discovery/diagnosis.json'),data,support(p,data),path/'trial')
    result=dict(proposal=record,promoted=False)
    if record['accepted']:
        extra=_run_models(path,'discovery',inputs,[E],record)
        previous=pd.read_csv(batch/'discovery/metrics.csv',float_precision='round_trip')
        result['paired']=review(pd.concat([previous,extra]),[E])
    write(path/'result.json',result)
    if configuration()!=config:raise ValueError('code changed while running')
    seal(path)
    print('proposal',record['formula'],record['reason'],flush=True)


def finalize(batch,passed,record):
    if not passed:return dict(status='sealed_unopened',promoted=False,passed=[])
    models=[LEGACY,PRICE,'unconstrained_4family',B]+[k for k in passed if k!=B]
    result=evaluate_stage(batch,'final',models,record,passed)
    result['status']='restricted_out_of_sample'
    return result


def validate(batch):
    verify(batch/'proposal')
    if read(batch/'proposal/lock.json')['discovery']!=verify(batch/'discovery'):
        raise ValueError('changed discovery record')
    record=read(batch/'proposal/result.json')['proposal']
    models=CORE+([E] if record['accepted'] else [])
    internal=evaluate_stage(batch,'internal',models,record,models[3:])
    final=finalize(batch,internal['passed'],record)
    result=dict(internal_passed=internal['passed'],final=final,promoted=False)
    write(batch/'result.json',result)
    if final['passed']:write(batch/'candidate_for_review.json',result)
    print('internal',internal['passed'],'final',final['status'],final['passed'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['discover','propose','validate'])
    stage=parser.parse_args().stage
    if stage=='discover':
        evaluate_stage(BATCH,'discovery',CORE,candidates=[B,C])
    elif stage=='propose':
        proposal(BATCH)
    else:
        validate(BATCH)
