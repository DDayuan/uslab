"""Two exploratory changes to B. Never used by daily scoring or the qualification gate."""
import hashlib

import lightgbm as lgb
import numpy as np
import pandas as pd

from .regime_2026 import inputs, OUTPUT, END, period_days
from .family_run import B, SEEDS, verify, read, write, reserve, seal
from .data import sha, ROOT
from .joint_model import support, _training, _layout, audit_paths
from .diagnostics import measure, H
from .evaluate import folds, PARAMS, ROUNDS
from .signals import tracks

DELAY=2
STATE=('breadth20','style20')
ARMS=('baseline','balanced_training','state_inputs')


def style_gap(y,up,down):
    missing=((up|down)&~np.isfinite(y)).any(axis=1)
    return (y.where(up).mean(axis=1)-y.where(down).mean(axis=1)).mask(missing)


def observable(p,ok):
    """Two continuous tech-pool observations at the signal close."""
    close,op=p['close'],p['open']
    ret=(close/close.shift(H)-1).where(ok)
    breadth=ret.gt(0).where(ret.notna()).mean(axis=1)
    # Signal T-22, known T-20 entry to today's open. No forward return input.
    mask=tracks(p)
    past={k:(ok&v).shift(H+DELAY,fill_value=False) for k,v in mask.items()}
    gap=style_gap(op/op.shift(H)-1,past['continuation'],past['reversal'])
    return pd.DataFrame(dict(breadth20=breadth,style20=gap))


def balanced(gap,n):
    """Training-only counterfactual. Equalize total example mass for the two styles."""
    a=n[gap>0].sum()
    b=n[gap<0].sum()
    if min(a,b)==0:raise ValueError('both styles required')
    w=pd.Series(1.,index=gap.index)
    w.loc[gap>0]=(a+b)/(2*a)
    w.loc[gap<0]=(a+b)/(2*b)
    return w


def sample(p,ok,tr):
    target,missing=_training(p['open'],ok,tr)
    y=target.where(ok.iloc[tr])
    z=y.sub(y.mean(axis=1),axis=0).div(y.std(axis=1,ddof=0),axis=0)
    masks=tracks(p)
    up=ok.iloc[tr]&masks['continuation'].iloc[tr]
    down=ok.iloc[tr]&masks['reversal'].iloc[tr]
    gap=style_gap(y,up,down)
    n=np.isfinite(z).sum(axis=1)
    diagnostic=pd.DataFrame(dict(rows=n,trend_n=up.sum(axis=1),pullback_n=down.sum(axis=1),
                                 spread=gap,pool=y.mean(axis=1),weight=balanced(gap,n)))
    return z,diagnostic,missing


def fit_arm(arm,seed,d,ok,tr,va,z,stats,context,control):
    owners,channels=_layout(B,None)
    cols=list(owners)
    frames=[d[k].values for k in cols]
    if arm=='state_inputs':
        for k in STATE:
            cols.append(k)
            frames.append(np.broadcast_to(context[k].values[:,None],ok.shape))
            for group in channels:group.append(k)
    allowed=[[cols.index(k) for k in group] for group in channels]
    params=dict(PARAMS,seed=seed,interaction_constraints=allowed)
    if control:params.update(colsample_bytree=1.,subsample=1.,subsample_freq=0)
    x=np.stack(frames,axis=-1)
    used=np.isfinite(z.to_numpy())
    weights=None
    if arm=='balanced_training':
        weights=np.broadcast_to(stats.weight.values[:,None],used.shape)[used]
    ds=lgb.Dataset(x[tr][used],label=z.values[used],weight=weights,feature_name=cols)
    model=lgb.train(params,ds,num_boost_round=ROUNDS)
    evidence=audit_paths(model.dump_model()['tree_info'],allowed)
    evidence.update(digest=hashlib.sha256(model.model_to_string().encode()).hexdigest(),
                    splits=dict(zip(cols,model.feature_importance().tolist())))
    i,j=np.nonzero(ok.iloc[va].values)
    a=np.full(ok.shape,np.nan)
    a[va[i],j]=model.predict(x[va[i],j],num_threads=PARAMS['num_threads'])
    return pd.DataFrame(a,index=ok.index,columns=ok.columns),evidence


def main():
    archive=OUTPUT/END
    ref=verify(archive)
    old=read(archive/'audit.json')
    p,u,d,op,_,_=inputs()
    ok=support(p,d)
    context=observable(p,ok)
    ix=ok.index
    spans=period_days(op.index)
    # The two earlier windows share a 2025 model and keep the original 25-session cutoff.
    for key,start,end in [('discovery','2024-01-01','2025-06-30'),
                          ('internal','2025-07-01','2025-12-31')]:
        spans[key]=np.flatnonzero((ix>=start)&(ix<=end))[:-25]
    out=reserve(OUTPUT,'state-pilot-01',dict(archive=ref,script=sha(ROOT/'alpha/state_pilot.py'),
        models=ARMS,indicators=STATE,diagnostic_only=True,promoted=False))
    rows=[]
    audits=[]
    for part,windows in [('earlier',['discovery','internal']),('2026',['H1','H2','YTD'])]:
        days=np.unique(np.concatenate([spans[k] for k in windows]))
        price=p['open'] if part=='earlier' else op
        frames={}
        for tr,year in folds(ix):
            va=np.intersect1d(days,year)
            if not len(va):continue
            if tr[-1]+45>=year[0]:raise ValueError('purge')
            y,stats,missing=sample(p,ok,tr)
            vintage=ix[va[0]].year
            stats.loc[stats.rows>0].to_csv(out/f'train_{vintage}.csv',index_label='signal')
            print('test year',vintage,'last training signal',ix[tr[-1]].date(),flush=True)
            for seed,ctrl in [*((k,False) for k in SEEDS),(42,True)]:
                for arm in ARMS:
                    scores,audit=fit_arm(arm,seed,d,ok,tr,va,y,stats,context,ctrl)
                    if arm=='baseline' and not ctrl and part=='2026':
                        reference=next(t for t in old if t['name']==B and t['seed']==seed)
                        if audit['digest']!=reference['audit']['folds'][0]['model_sha256']:
                            raise ValueError('different baseline')
                    audits.append(dict(seed=seed,control=ctrl,arm=arm,year=vintage,missing=missing,**audit))
                    key=(arm,seed,ctrl)
                    if key not in frames:frames[key]=scores
                    else:frames[key].iloc[va]=scores.iloc[va]
        for (arm,seed,ctrl),pred in frames.items():
            for window in windows:
                result,*_=measure(pred,price,spans[window],u.industry,DELAY,ok)
                rows.append(dict(window=window,arm=arm,seed=seed,control=ctrl,**result))
    context.to_csv(out/'observed.csv',index_label='signal')
    write(out/'audit.json',audits)
    metrics=pd.DataFrame(rows)
    metrics.to_csv(out/'metrics.csv',index=False)
    summary=metrics[~metrics.control].groupby(['window','arm'])[
        ['periods','gain','dd','rank_ic','net_ir','tail_loss_rate_15pct']].median()
    summary.to_csv(out/'median.csv')
    print(summary.round(4).to_string())
    seal(out)


if __name__=='__main__':main()
