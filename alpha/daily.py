"""Daily USD paper portfolio. T close -> T+2 open -> 20 sessions. No orders."""
import argparse
import numpy as np
import pandas as pd
from feeds import save
from sessions import completed,calendar,next_session
from cashroa.replay import run,stats
from .data import ROOT,sha
from .daily_inputs import collect
from .evaluate import labels,folds,fit,weights,leg
from .signals import tracks,align_reports,REPORTS
from .factors import features,BASE
from .independent import ratios

OUT=ROOT/'alpha/output/daily'
TARGET=.20
H=20

def predict(p,q,history):
    op=p['open']
    data={**features(p),**align_reports(q,op.index,op.columns)}
    y=labels(op,H,2).values
    result={}
    attrib={}
    for route,state in tracks(p).items():
        cols=list(BASE)+(REPORTS if route=='reversal' else [])
        x=np.stack([data[k].values for k in cols],axis=-1)
        valid=state.values & np.isfinite(x[:,:,:len(BASE)]).all(axis=2)
        frame=op*np.nan
        for tr,va in folds(op.index):
            if not history and va[-1]!=len(op)-1:continue
            if tr[-1]+45>=va[0]:raise ValueError('purge')
            details={}
            frame.iloc[va]=fit(x,y,tr,va,support=valid,explain=details if va[-1]==len(op)-1 else None)
            for i,values in details.items():
                attrib[op.columns[i]]=dict(zip(cols+['bias'],values))
        result[route]=frame
    return result,data,pd.DataFrame.from_dict(attrib,orient='index').add_prefix('effect_')

def allocate(row,close,n=10):
    # Equal sharing at a rank tie, then inverse realised volatility.
    if row.count()<=10:return np.zeros(len(row)),0.
    raw=weights(row,n)
    chosen=raw>0
    ret=close.iloc[:,chosen].pct_change(fill_method=None)
    recent=ret.tail(H)
    vol=recent.std().values
    if len(recent)!=H or recent.isna().any().any() or not (vol>0).all():
        raise ValueError('unverified risk window')
    raw[chosen]/=vol
    raw/=raw.sum()
    # Historical stress proxy: today's fixed mix rebalanced daily, common dates only.
    paths=ret.dropna().values@raw[chosen]
    nav=np.r_[1.,(1+paths).cumprod()]
    stress=float((1-nav/np.maximum.accumulate(nav)).max())
    return raw*min(1.,TARGET/stress if stress else 1.),stress

def replay(p,scores):
    op=p['open']
    rows=[]
    legs={k:[] for k in ('pool','top10','risk5','risk10')}
    for i in range(op.index.searchsorted('2024-01-01'),len(op)-H-2,H):
        r=scores.iloc[i]
        path=op.iloc[i+2:i+3+H]
        for k in legs:
            if r.count()<=10:
                zero=np.zeros(len(r))
                part=(path.index,zero,np.ones(H+1),zero)
            elif k.startswith('risk'):
                w,_=allocate(r,p['close'].iloc[:i+1],int(k[4:]))
                ix,_,gross,end=leg(path,w/w.sum())
                part=(ix,w,1+w.sum()*(gross-1),end*w.sum())
            else:part=leg(path,weights(r,int(r.count()) if k=='pool' else 10))
            legs[k].append(part)
    nav=pd.DataFrame({k:run(v,cost=.001)[0] for k,v in legs.items()})
    for k in nav:
        s=nav[k]
        row=stats(s)
        for year,g in s.pct_change().groupby(s.index.year):
            row[str(year)]=(1+g).prod()-1
        rows.append(dict(strategy=k,active=sum(x[1].sum()>0 for x in legs[k]),**row))
    return pd.DataFrame(rows),nav

def build(p,u,q,history=False):
    pred,data,attrib=predict(p,q,history)
    c=p['close']
    date=c.index[-1]
    w,stress=allocate(pred['continuation'].iloc[-1],c)
    r=ratios(q[q.signal==str(date.date())]).set_index('t').loc[u.index].copy()
    r['industry']=u.industry
    r['company']=u['name']
    r=r.join(attrib)
    r['weight']=w
    r['prior20']=c.iloc[-2]/c.iloc[-22]-1
    r['vol20']=c.pct_change(fill_method=None).tail(H).std()
    r['route']='excluded'
    r['score']=np.nan
    for k,f in pred.items():
        v=f.iloc[-1].dropna()
        r.loc[v.index,'route']=k
        r.loc[v.index,'score']=v
    for k in BASE:r[k]=data[k].iloc[-1]
    r['rank']=r.groupby('route').score.rank(ascending=False,method='min')
    r=r.sort_values(['route','rank'])
    r.index.name='t'
    return r,stress,pred['continuation']

def main(history=False):
    day=completed()
    print('US close',day,flush=True)
    p,u,q,proof=collect(day)
    r,stress,scores=build(p,u,q,history)
    out=OUT/day
    out.mkdir(parents=True,exist_ok=True)
    if history:
        metrics,nav=replay(p,scores)
        print(metrics.round(4).to_string(index=False))
        metrics.to_csv(out/'comparison.csv',index=False)
        nav.to_csv(out/'nav.csv')
    entry=next_session(next_session(day))
    review=str(calendar().session_offset(day,H).date())
    if day!=completed():raise ValueError('new session closed, repeat')
    r.to_csv(out/'ranking.csv',encoding='utf-8-sig')
    info=dict(day=day,entry=entry,review=review,cash=1-r.weight.sum(),stress=stress,
              universe_asof='2026-12-18',inputs=str(proof.relative_to(ROOT)),
              model={name:sha(ROOT/'alpha'/name) for name in
                     ('daily.py','daily_inputs.py','evaluate.py','signals.py','data.py','factors.py')},
              source=sha(proof),ranking=sha(out/'ranking.csv'),paper_only=True)
    save(out/'summary.json',info)
    from .daily_page import render,dashboard
    (out/'index.html').write_text(render(dashboard()),encoding='utf8')
    print(info)
    print(r.groupby('route').head(6)[['route','rank','close','weight','prior20','vol20','PE','score']].round(5))
    return out

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--check',action='store_true')
    a.add_argument('--open',action='store_true')
    args=a.parse_args()
    out=main(args.check)
    if args.open:
        import subprocess,sys
        raise SystemExit(subprocess.call([sys.executable,'-X','utf8','-m','fundamentals.dashboard','--open'],cwd=ROOT))
