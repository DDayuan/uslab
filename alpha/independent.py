"""B: unblended accounting, operating benchmarks and relative valuation, outside the trading models."""
import json
import numpy as np
import pandas as pd
from .tracks import PANEL,SOURCE,ROOT,IND,COVER
from .data import load,sha,members
from .run import save
from .evaluate import ic,labels,portfolios
from .factors import neutral
from forward.run import validate

ARCHIVE=ROOT/'forward/output/report.json'
FLOWS=('sales','operating','net','cfo','fcf')
MULTIPLES=dict(PE='net',PS='sales',PFCF='fcf')
CONFIG=dict(horizons=[60,120],delay=2,validation=[2024,2025],multiples=MULTIPLES,
    flows=FLOWS,scenario='median realized annual change scaled by starting assets',
    benchmark='unchanged trailing twelve months',blending=False,exposure_to_A=False)

def ratios(rows):
    x=rows.copy()
    x['fcf']=x.cfo-x.capex
    for k,f in MULTIPLES.items():
        x[k]=x.capital.where(x.capital.gt(0))/x[f].where(x[f].gt(0))
    return x

def valuation(q,k):
    # Separate comparisons. Never include the company in its peer set or today's
    # observation in its expanding historical reference.
    data=q.sort_values(['t','signal']).reset_index(drop=True)
    fields=['signal','t','industry','price',k]
    out=data[fields].rename(columns={k:'multiple'}).copy()
    out['basis']=k
    peer=data[['signal','industry','t',k]].rename(columns={'t':'other',k:'peer'})
    pair=data[['signal','industry','t']].merge(peer,on=['signal','industry'])
    pair=pair[pair.t!=pair.other].dropna(subset=['peer'])
    ref=pair.groupby(['signal','t']).peer
    summary=ref.agg(peer_count='size',peer_multiple='median')
    for name,num in [('low',.25),('high',.75)]:
        summary['peer_'+name]=ref.quantile(num)
    out=out.join(summary,on=['signal','t'])
    out['peer_count']=out.peer_count.fillna(0).astype(int)
    out['own_count']=out.multiple.notna().groupby(out.t).cumsum()-out.multiple.notna().astype(int)
    for name,num in [('low',.25),('multiple',.5),('high',.75)]:
        out['own_'+name]=out.groupby('t').multiple.transform(lambda x:x.shift().expanding().quantile(num))
    for kind in ('own','peer'):
        ref=out[kind+'_multiple']
        out[kind+'_gap']=ref/out.multiple-1
        out[kind+'_median_usd']=out.price*ref/out.multiple
        for side in ('low','high'):
            col=kind+'_'+side
            out[col]=out[col].where(out[kind+'_count']>=2)
            out[col+'_usd']=out.price*out[col]/out.multiple
    return out

def fiscal_pairs(q):
    # Same issuer, same fiscal quarter one year later. Calendar anniversary or
    # 52/53-week fiscal year. Require a unique match, never substitute adjacent periods.
    prior=q.rename(columns={c:'prior_'+c for c in q if c!='t'})
    match=q.merge(prior,on='t')
    days=(match.end-match.prior_end).dt.days
    sel=days.isin([364,365,366,371])&(match.signal>match.prior_signal)
    if 'form' in q:sel&=match.form.str[:4]==match.prior_form.str[:4]
    match=match[sel]
    return match[~match.duplicated(['t','end'],keep=False)&~match.duplicated(['t','prior_end'],keep=False)]

def forecast(q,pairs,field):
    # Estimate each company's own one-fiscal-year change from disclosed pairs only.
    # Scale by starting assets so losses and changes of sign remain meaningful.
    a=q[['t','signal','end','assets',field]].rename(columns={field:'actual_at_signal'}).copy()
    changes=(pairs[field]-pairs['prior_'+field])/pairs.prior_assets.where(pairs.prior_assets>0)
    realized=pairs[['t','signal']].assign(change=changes).dropna()
    history=a[['t','end','signal']].merge(realized.rename(columns={'signal':'available'}),on='t')
    history=history[history.available<=history.signal]
    ref=history.groupby(['t','end']).change
    stats=ref.agg(observations='size',median='median')
    stats['low']=ref.quantile(.25)
    stats['high']=ref.quantile(.75)
    a=a.join(stats,on=['t','end'])
    a['observations']=a.observations.fillna(0).astype(int)
    for src,dst in [('median','estimate'),('low','case_low'),('high','case_high')]:
        a[dst]=a.actual_at_signal+a[src]*a.assets
        if src!='median':a[dst]=a[dst].where(a.observations>=2)
    a['metric']=field
    return a

def operating_review(q,out):
    fact=q.dropna(subset=['end','filed','assets']).sort_values(['t','signal'])
    fact=fact.drop_duplicates(['t','end'],keep='first')
    pairs=fiscal_pairs(fact)
    frames=[]
    for k in FLOWS:
        pred=forecast(fact,pairs,k)
        outcomes=pairs[['t','prior_end','signal','end',k]].rename(columns={
            'prior_end':'end','signal':'observed','end':'next_period',k:'actual_later'})
        frames.append(pred.merge(outcomes,on=['t','end'],how='left',validate='one_to_one'))
    all_rows=pd.concat(frames,ignore_index=True)
    # Score only results observable by the historical cutoff. Archive scenarios never feed A.
    s=all_rows[all_rows.signal.dt.year.isin(CONFIG['validation'])&
               (all_rows.observed<=pd.Timestamp('2025-12-31'))].dropna(subset=['actual_later','estimate']).copy()
    if (s.observed<=s.signal).any():raise ValueError('outcome leakage')
    for name,col in [('estimate','estimate'),('unchanged','actual_at_signal')]:
        s[name+'_error']=abs(s[col]-s.actual_later)/s.assets
    s.to_csv(out/'operating_validation.csv',index=False)
    grouped=s.groupby('metric')
    errors=grouped.agg(n=('t','size'),companies=('t','nunique'),first=('signal','min'),
        last=('observed','max'),mae_assets=('estimate_error','mean'),naive_mae_assets=('unchanged_error','mean'))
    errors.to_csv(out/'operating_errors.csv')
    latest=all_rows.sort_values('signal').groupby(['t','metric']).tail(1)
    last=q.loc[q.signal==q.signal.max(),['t','end']]
    latest=latest.merge(last,on=['t','end']).drop(columns=['observed','actual_later','next_period'])
    latest.to_csv(out/'operating_scenarios.csv',index=False)
    return errors

def _stats(series,positions,h):
    # Bartlett covariance in trading-session distance, observations are month-end.
    mask=series.notna().values
    vals=series.values[mask]
    ix=np.asarray(positions)[mask]
    if not len(vals):return {}
    diff=vals-vals.mean()
    weights=np.maximum(0,1-np.abs(ix[:,None]-ix[None,:])/h)
    variance=diff@weights@diff
    return dict(n_months=len(vals),rank_ic=vals.mean(),hac_t=vals.sum()/np.sqrt(variance) if variance>0 else None)

def valuation_review(table,op,groups,out):
    result=[]
    for h in CONFIG['horizons']:
        y=labels(op,h,2)
        for k,obs in table.groupby('basis'):
            ix=pd.DatetimeIndex(sorted(obs.signal.unique()))
            ix=ix[ix.year.isin(CONFIG['validation'])&ix.isin(op.index[:-h-2])]
            pos=op.index.get_indexer(ix)
            chosen=[]
            for i in pos:
                if not chosen or i>=chosen[-1]+h:chosen.append(i)
            for basis in ('peer','own'):
                x=obs.pivot(index='signal',columns='t',values=basis+'_gap').reindex(index=ix,columns=op.columns)
                ret=y.reindex(ix)
                if (x.notna()&ret.isna()).any().any():raise ValueError('missing valuation outcome')
                raw=ic(x,ret)
                within=ic(neutral(x,groups),neutral(ret.where(x.notna()),groups))
                # Month-end starts need not abut. Fully exit with costs for every standalone holding.
                standalone=[]
                for i in chosen:
                    row=x.loc[op.index[i]]
                    if row.count()<=10:continue
                    from .evaluate import weights,leg
                    ref=weights(row,int(row.count()))
                    top=weights(row,10)
                    path=op.iloc[i+2:i+h+3]
                    _,_,g,_=leg(path,top)
                    _,_,b,_=leg(path,ref)
                    charge=(1-.001)/(1+.001)
                    standalone.append(dict(basis=basis,metric=k,h=h,signal=op.index[i],entry=path.index[0],
                        exit=path.index[-1],names=row.count(),net=g[-1]*charge-1,pool=b[-1]*charge-1,
                        dd=(1-g/np.maximum.accumulate(g)).max(),pool_dd=(1-b/np.maximum.accumulate(b)).max()))
                legs=pd.DataFrame(standalone)
                if legs.empty:raise ValueError('no eligible comparison')
                legs.to_csv(out/f'{k}_{basis}_{h}_legs.csv',index=False)
                result.append(dict(metric=k,basis=basis,h=h,**_stats(raw,pos,h),neutral_ic=within.mean(),
                    ic_2024=raw[raw.index.year==2024].mean(),ic_2025=raw[raw.index.year==2025].mean(),
                    legs=len(legs),mean_return=legs.net.mean(),pool_return=legs.pool.mean(),
                    mean_excess=(legs.net-legs.pool).mean(),wins=int((legs.net>legs.pool).sum()),
                    worst_leg_dd=legs.dd.max(),pool_worst_leg_dd=legs.pool_dd.max()))
    pd.DataFrame(result).to_csv(out/'valuation_validation.csv',index=False)

def study(out):
    if sha(PANEL)!=json.loads(SOURCE.read_bytes())['panel']:raise ValueError('SEC source mismatch')
    u=members('tech')
    p,_=load(u)
    raw=pd.read_csv(PANEL,parse_dates=['signal','end','filed','annualFiled','bridgeFiled'])
    q=raw[raw.t.isin(u.index)].copy()
    if q.duplicated(['signal','t']).any() or any((q[k]>=q.signal).any()
            for k in ['filed','annualFiled','bridgeFiled']):raise ValueError('report date')
    if (q.filed.isna()&q.sales.notna()).any():raise ValueError('unattributed fact')
    if not np.allclose(q.capital,q.splitShares*q.price,equal_nan=True):raise ValueError('split mismatch')
    q['industry']=q.t.map(u.industry)
    q=ratios(q)
    cols=['t','industry','signal','filed','form','end','url','accession','bridgeUrl','annualUrl',
          'price','splitShares','capital','assets',*FLOWS,'capex','margin','quality','growth','marginChange',
          *MULTIPLES,'issue','unitIssue']
    q[cols].to_csv(out/'evidence.csv',index=False)
    q.loc[q.signal==q.signal.max(),cols].to_csv(out/'snapshot.csv',index=False)
    data=pd.concat([valuation(q,k) for k in MULTIPLES],ignore_index=True)
    data.loc[data.signal==data.signal.max()].to_csv(out/'relative_values.csv',index=False)
    valuation_review(data,p['open'].loc[:'2025'],u.industry,out)
    errors=operating_review(q,out)
    print(errors.to_string())
    archive=json.loads(ARCHIVE.read_bytes())
    validate(archive)
    # Keep the dated forecast evidence entirely separate, including different as-of dates.
    save(out/'archived_forward.json',dict(day=archive['day'],expires=archive['expires'],
        status='expired source evidence only; excluded from all historical validation',
        rows=[{k:r[k] for k in ('t','guide','guidanceCheck','span','bridge','cons','years')} for r in archive['rows']]))
