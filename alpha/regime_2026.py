"""Post-hoc 2026 style study, explicitly outside the original promotion gate.

Run once with python -m alpha.regime_2026. No promotion, parameter search,
LLM calls, live recommendations or writes to the original experiment.
"""
import numpy as np
import pandas as pd

from cashroa.replay import stats
from .data import ROOT, IND, COVER, load, sha
from .daily_inputs import BASE as CACHE
from .diagnostics import H, COST, _curve
from .evaluate import labels, weights, leg, ic
from .family_inputs import DAY, load_panel
from .family_run import (BATCH,CORE,SEEDS,E,LEGACY,configuration,prefix_hash,
                         read,write,verify,seal,reserve)
from .joint_model import predict,support
from .evolve_family import materialize
from .signals import tracks

END='2026-12-24'
RECEIPT='34ebe80cd1120d908937f060351d8d083dc233f80d8595da84e17b0a169de282'
OUTPUT=ROOT/'alpha/output/regime_2026'
ANCHORS={'H1':('2026-01-01','2026-06-30'),'H2':('2026-07-01',END),
         'YTD':('2026-01-01',END)}
DELAY=2


def period_days(ix):
    if not ix.is_unique or not ix.is_monotonic_increasing or ix[-1]!=pd.Timestamp(END):
        raise ValueError('invalid evaluation calendar')
    return {key:np.flatnonzero((ix>=start)&(ix<=end))[:-(H+DELAY)]
            for key,(start,end) in ANCHORS.items()}


def compare_groups(ret,up,down,industry):
    if (up&down).any().any() or ((up|down)&~np.isfinite(ret)).any().any():
        raise ValueError('invalid style samples')
    result=pd.DataFrame(index=ret.index)
    peers={}
    for key,eligible in [('trend',up),('pullback',down)]:
        x=ret.where(eligible)
        result[key]=x.mean(axis=1)
        result[key+'_n']=x.count(axis=1)
        peers[key]=x.T.groupby(industry).mean().T
    result['gap']=result.trend-result.pullback
    residual=peers['trend']-peers['pullback']
    result['paired_industries']=residual.count(axis=1)
    result['same_industry_gap']=residual.mean(axis=1)
    return result


def basket(op,scores,days,select):
    legs=[]
    periods=[]
    for i in days[::H]:
        day=op.index[i]
        row=scores.loc[day]
        window=op.iloc[i+DELAY:i+DELAY+H+1]
        if len(window)!=H+1:raise ValueError('partial holding')
        n=int(row.count())
        if n==0 or (select and n<=10):
            w=np.zeros(len(row))
            legs.append((window.index,w,np.ones(H+1),w))
        else:
            w=weights(row,10 if select else n)
            legs.append(leg(window,w))
        periods.append(dict(signal=day,entry=window.index[0],exit=window.index[-1],
                            eligible=n,cash=not w.any(),tickers=' '.join(row.index[w>0])))
    curve,turn=_curve(legs)
    # Record the next rebalance fee in the new leg, not the expiring one.
    marks=np.array([1.,*(curve.loc[dates[0]]*gross[-1] for dates,_,gross,_ in legs)])
    marks[-1]=curve.iloc[-1]
    for record,net in zip(periods,marks[1:]/marks[:-1]-1,strict=True):
        record['net']=float(net)
    result=dict(**stats(curve),cash_periods=sum(r['cash'] for r in periods),
                periods=len(periods),turnover=turn/len(periods))
    return result,periods,curve


def inputs():
    config=configuration()
    locks={}
    for stage in ('discovery','proposal','internal'):
        folder=BATCH/stage
        locks[stage]=verify(folder)
        if read(folder/'lock.json')['config']!=config:raise ValueError('original model changed')
    record=read(BATCH/'proposal/result.json')['proposal']
    daily=CACHE/'daily'/END
    if sha(daily/'verified.json')!=RECEIPT:raise ValueError('unverified extension')
    m=read(daily/'verified.json')
    if m['day']!=END or m['industry']!=sha(IND) or m['coverage']!=sha(COVER):
        raise ValueError('daily universe')
    p,u,data,proof=load_panel(DAY)
    old=read(BATCH/'internal/sources.json')
    if prefix_hash(p,data,old['through'])!=old['prefix']:raise ValueError('historical inputs changed')
    # Features end on Dec 18. Even the latest settled signal is Nov 23.
    # Use the same dual-source Dec 24 snapshot for all evaluation opens.
    q,_=load(u,batch=(END,daily,m['inputs']))
    op=q['open']
    if not op.index[:len(p['open'])].equals(p['open'].index):
        raise ValueError('calendar alignment')
    if not (np.isfinite(op.loc['2026'])&(op.loc['2026']>0)).all().all():
        raise ValueError('unverified evaluation price')
    if not op.columns.equals(u.index):raise ValueError('universe changed')
    gap=(labels(op,H,DELAY)-labels(p['open'],H,DELAY)).loc['2026':].abs().max().max()
    if not np.isfinite(gap) or gap>.001:raise ValueError('snapshot discrepancy')
    proof.update(outcomes=RECEIPT,max_overlapping_return_gap=gap,archive=locks)
    return p,u,data,op,record,proof


def main():
    lock=dict(hypothesis='H1 trend beats pullback, H2 pullback beats trend',
              windows=ANCHORS,delay=DELAY,hold=H,single_side=COST,
              models=CORE+[E],seeds=SEEDS,code=sha(ROOT/'alpha/regime_2026.py'),
              status='retrospective only, 2026 viewed',promoted=False,source=RECEIPT)
    folder=reserve(OUTPUT,END,lock)
    p,u,data,op,record,proof=inputs()
    write(folder/'sources.json',proof)
    days=period_days(op.index)
    all_days=days['YTD']
    if all_days[-1]>=len(p['open']):raise ValueError('feature dates')
    ok=support(p,data)
    masks=tracks(p)
    portfolios={'pool':ok,'trend':ok&masks['continuation'],'pullback':ok&masks['reversal']}
    y=labels(op,H,DELAY)
    dates=op.index[all_days]
    rolling=compare_groups(y.loc[dates],portfolios['trend'].loc[dates],
                           portfolios['pullback'].loc[dates],u.industry)
    rolling['exit']=op.index[all_days+H+DELAY]
    rolling.to_csv(folder/'rolling.csv',index_label='signal')
    metrics,periods,navs,audits=[],[],[],[]

    def evaluate(name,seed,scores):
        select=seed!=0
        for span,idx in days.items():
            tag=dict(span=span,model=name,seed=seed)
            summary,book,nav=basket(op,scores,idx,select)
            if select:
                i=op.index[idx]
                summary['rank_ic']=ic(scores.loc[i],y.loc[i]).mean()
            metrics.append(dict(**tag,**summary))
            periods.extend(dict(**tag,**r) for r in book)
            navs.append(nav.rename('nav').to_frame().assign(**tag))

    for name,mask in portfolios.items():
        evaluate(name,0,mask.astype(float).where(mask))
    extra=dict(family=record['family'],replace=record['replace'],
               values=materialize(record,data,ok))
    for name in CORE+[E]:
        print(name,flush=True)
        for seed in SEEDS:
            score,parts,audit=predict(p,data,name,seed,False,all_days,extra if name==E else None)
            audits.append(dict(name=name,seed=seed,audit=audit))
            if name==LEGACY:
                for style,pred in [('trend',score),('pullback',parts['reversal'])]:
                    if not pred.loc[dates].notna().equals(portfolios[style].loc[dates]):
                        raise ValueError('changed route')
                    evaluate(style+'_10',seed,pred)
            else:
                if not score.loc[dates].notna().equals(ok.loc[dates]):
                    raise ValueError('changed support')
                evaluate(name,seed,score)
    table=pd.DataFrame(metrics)
    table.to_csv(folder/'metrics.csv',index=False)
    pd.DataFrame(periods).to_csv(folder/'periods.csv',index=False)
    pd.concat(navs).to_csv(folder/'nav.csv',index_label='session')
    write(folder/'audit.json',audits)
    med=table.groupby(['model','span'])[['gain','dd','cash_periods','rank_ic']].median()
    med.to_csv(folder/'median.csv')
    print(med.unstack().round(4).to_string())
    write(folder/'result.json',dict(promoted=False,viewed_2026=True,purpose=lock['hypothesis']))
    seal(folder)


if __name__=='__main__':main()
