"""Paired, fully settled cross-sections and discovery-only family attribution."""
import numpy as np
import pandas as pd
from cashroa.replay import run,stats
from .evaluate import ic, labels, leg, weights, summarize
from .factors import neutral

FAMILY=('pullback_value','risk','event','trend')
PROFILE=('ivol_60','pullback_vol_ratio','prior_20d_ret','own_pfcf_gap','growth')
COST=.001
H=20
DISCOVERY_END='2025-06-30'


def centered(frame,mask):
    a=frame.where(mask)
    n=a.count(axis=1)
    return a.rank(axis=1).sub((n+1)/2,axis=0).div(n.where(n>=2),axis=0)


def quadrants(data,mask,op,industry,days):
    idx=op.index[days[::H]]
    x,y=[centered(data[k],mask).loc[idx] for k in ('own_pe_gap','idio_ret_60')]
    residual=neutral(labels(op,H,2).where(mask).loc[idx],industry)
    rows=[]
    for cheap in (True,False):
        for strong in (True,False):
            ok=(x.gt(0) if cheap else x.lt(0)) & (y.gt(0) if strong else y.lt(0))
            sample=residual.where(ok)
            rows.append(dict(above_median_discount=cheap,above_median_momentum=strong,
                             n=int(sample.count().sum()),periods=sample.mean(axis=1).count(),
                             industry_excess=sample.mean(axis=1).mean()))
    return pd.DataFrame(rows)


def _curve(legs):
    value,trades=run(legs,cost=COST)
    # The archived simulator marks to market on the last open. Liquidate here
    # so a finite evaluation window pays both sides, including the final sale.
    terminal=float(legs[-1][1].sum()>0)
    value.iloc[-1]*=1-COST*terminal
    return value,sum(t['turnover'] for t in trades)+terminal


def _ir(active):
    sd=active.std()
    return float(np.sqrt(252)*active.mean()/sd) if sd>0 else None


def _tail(h):
    return float(h.net.lt(-.15).mean()) if len(h) else None


def measure(score,op,days,industry,delay,support,legacy=False):
    if not len(days) or days[-1]+H+delay>=len(op) or not (np.diff(days)==1).all():
        raise ValueError('unsettled or noncontiguous window')
    ix=op.index[days]
    x=score.loc[ix]
    ok=support.loc[ix]
    if ((x.notna() & ~ok).any().any() or (not legacy and not x.notna().equals(ok))
            or np.isinf(x.values).any()):
        raise ValueError('invalid prediction support')
    y=labels(op,H,delay).loc[ix]
    if (ok & (~np.isfinite(y) | (y<=-1))).any().any():
        raise ValueError('unverified return')
    s=ic(x,y)
    n=ic(neutral(x,industry),neutral(y.where(x.notna()),industry))
    strategy,bench,positions=[],[],[]
    inactive=0
    for i in days[::H]:
        date=op.index[i]
        path=op.iloc[i+delay:i+delay+H+1]
        row=x.loc[date]
        pool=ok.loc[date].to_numpy()
        if pool.sum()<=10:raise ValueError('insufficient full support')
        bench.append(leg(path,pool/pool.sum()))
        if row.count()<=10:
            inactive+=1
            zero=np.zeros(len(row))
            strategy.append((path.index,zero,np.ones(len(path)),zero))
            continue
        w=weights(row,10)
        strategy.append(leg(path,w))
        net=(1+y.loc[date])*(1-COST)/(1+COST)-1
        base=net.iloc[pool].mean()
        for j in np.flatnonzero(w>0):
            positions.append((date,path.index[0],path.index[-1],row.index[j],
                              industry.iloc[j],w[j],net.iloc[j],base))
    h=pd.DataFrame(positions,columns=['signal','entry','exit','t','industry','weight','net','pool_net'])
    nav,turnover=_curve(strategy)
    pool,_=_curve(bench)
    curves=pd.DataFrame(dict(nav=nav,pool=pool))
    returns=curves.pct_change(fill_method=None)
    returns.iloc[0]=curves.iloc[0]-1
    active=returns.nav-returns.pool
    info=dict(delay=delay,periods=len(strategy)-inactive,inactive=inactive,
              turnover=turnover/len(strategy),net_ir=_ir(active),neutral_ic=n.mean(),
              tail_loss_rate_15pct=_tail(h),pool_gain=pool.iloc[-1]-1,
              pool_cagr=stats(pool)['cagr'],pool_dd=stats(pool)['dd'],
              **stats(nav),**summarize(s,H))
    yearly=[]
    for year in sorted(set(ix.year)):
        dates=active.index.year==year
        value=(returns.nav[dates]+1).cumprod()
        held=h if h.empty else h[h.signal.dt.year==year]
        yearly.append(dict(year=int(year),rank_ic=s[s.index.year==year].mean(),
                           neutral_ic=n[n.index.year==year].mean(),net_ir=_ir(active[dates]),
                           dd=(1-value/value.cummax().clip(lower=1)).max(),
                           gain=value.iloc[-1]-1 if len(value) else None,
                           tail_loss_rate_15pct=_tail(held)))
    return info,h,curves,yearly


def classify(h):
    h=h.copy()
    h['error']=(h.net<-.10)&(h.net<h.pool_net)
    h['winner']=(h.net>0)&(h.net>h.pool_net)
    g=h.groupby('signal')
    h['comparison']=~g.error.transform('any') & (g.net.rank(method='first')<=2)
    return h


def blame(average,rank_ic):
    table=pd.DataFrame(dict(mean_signed_shap=average,rank_ic=rank_ic),index=FAMILY)
    target=None
    if np.isfinite(table.to_numpy(dtype=float)).all():
        table['rank_sum']=(table.mean_signed_shap.rank(ascending=False)
                           +table.rank_ic.rank())
        target=table.rank_sum.idxmin()
    return target,table.to_dict(orient='index')


def retention(num,den):
    return num/den if den is not None and den>0 and num is not None else None


def _sample(frame,h):
    rows=frame.index.get_indexer(h.signal)
    cols=frame.columns.get_indexer(h.t)
    if (rows<0).any() or (cols<0).any():raise ValueError('holding alignment')
    return frame.to_numpy()[rows,cols]


def diagnose(parts,data,op,days,holdings,metrics,yearly):
    if (op.index[-1]>pd.Timestamp(DISCOVERY_END) or op.index[days[0]]<pd.Timestamp('2024-01-01')
        or days[-1]+H+5>=len(op)
        or (len(holdings) and holdings.exit.max()>op.index[-1])):
        raise ValueError('discovery only')
    h=classify(holdings)
    errors=h[h.error]
    winners=h[h.winner]
    y=labels(op,H,2).iloc[days]
    averages={f:_sample(parts[f],errors).mean() if len(errors) else np.nan for f in FAMILY}
    ranks={f:ic(parts[f].iloc[days],y).mean() for f in FAMILY}
    target,table=blame(averages,ranks)
    profile={}
    for k in PROFILE:
        def median(frame):
            a=_sample(data[k],frame)
            return np.nanmedian(a) if np.isfinite(a).any() else np.nan
        a,b=median(errors),median(winners)
        profile[k]=dict(errors=a,winners=b,diff=a-b)
    for name,frame in [('errors',errors),('winners',winners)]:
        profile[name+'_max_industry_share']=frame.industry.value_counts(normalize=True).max()
    ir={r['delay']:r['net_ir'] for r in metrics}
    decay={str(r['delay']):dict(rank_ic=r['rank_ic'],net_ir=r['net_ir']) for r in metrics}
    decay.update(ir_retention_d2_vs_d1=retention(ir[2],ir[1]),ir_retention_d5_vs_d2=retention(ir[5],ir[2]))
    return dict(start=str(op.index[days[0]].date()),end=str(op.index[-1].date()),
                signal_end=str(op.index[days[-1]].date()),
                errors=len(errors),winners=len(winners),comparison=int(h.comparison.sum()),
                target_family=target,family_blame=table,trap_profile=profile,
                delay_decay=decay,yearly_stability=yearly,promoted=False)
