"""Daily state and point-in-time features. Data frames are sessions by ticker."""
import numpy as np
import pandas as pd

GROUPS={
 'A020':['gap_shock','gap_repair','relative_volume','relative_return','reclaim','breakout'],
 'A046':['prior_speed','recent_speed','acceleration','efficiency','downside','drawdown','distance_low'],
 'A101':['pressure','upper_wick','lower_wick','volume_pressure','accumulation']
}
REPORTS=['quality','growth','earningsYield','fcfYield','marginChange']
TECH={'intraday','volume_change','gap','pressure','range_pct','returns'}|set(sum(GROUPS.values(),[]))

def tracks(p):
    c=p['close']
    past=c.shift()/c.shift(21)-1
    return {'reversal':past.lt(0),'continuation':past.gt(0)}

def technical(p,groups=None):
    c,o,h,l,v=[p[k] for k in ('close','open','high','low','volume')]
    lag=c.shift()
    returns=c/lag-1
    spread=(h-l).where(h>l)
    gap=o-lag
    rv=v/v.shift().rolling(20).median()
    sigma=np.log(c/lag).shift().rolling(20).std().replace(0,np.nan)
    pressure=(2*c-h-l)/spread
    speed=np.log(c/c.shift(10))/10
    changes=c.diff()
    floor=l.shift().rolling(20).min()
    cap=h.shift().rolling(20).max()
    d=dict(returns=returns,intraday=c/o-1,volume_change=np.log(v).diff(),gap=gap/lag,
           range_pct=spread/lag,gap_shock=np.log(o/lag)/sigma,
           gap_repair=(c-o)/(-gap).replace(0,np.nan),relative_volume=rv,
           reclaim=((l<floor)&(c>=floor)).astype(float).where(l.notna()&floor.notna()&c.notna()),
           breakout=(c>cap).astype(float).where(c.notna()&cap.notna()),
           prior_speed=speed.shift(10),recent_speed=speed,acceleration=(speed-speed.shift(10))/sigma,
           efficiency=(c-c.shift(20)).abs()/changes.abs().rolling(20).sum().replace(0,np.nan),
           downside=np.sqrt(returns.clip(upper=0).pow(2).rolling(20).mean()),
           drawdown=c/c.rolling(20).max()-1,distance_low=c/floor-1,
           pressure=pressure,upper_wick=(h-np.maximum(o,c))/spread,lower_wick=(np.minimum(o,c)-l)/spread,
           volume_pressure=pressure*rv,accumulation=(pressure*v).rolling(20).sum()/v.rolling(20).sum())
    if groups is not None:
        # Peer return excluding the stock itself. Singleton industries stay missing.
        g=returns.T.groupby(groups)
        peers=(g.transform('sum').T-returns)/(g.transform('count').T-1).replace(0,np.nan)
        d['relative_return']=returns-peers
    return {k:y.where(np.isfinite(y)) for k,y in d.items()}

def align_reports(rows,dates,tickers,fields=REPORTS):
    # Align to the archived signal date, not the fiscal period or a revision date.
    q=rows.loc[rows.t.isin(tickers),['signal','filed','t',*fields]].copy()
    q['signal']=pd.to_datetime(q.signal)
    q['filed']=pd.to_datetime(q.filed)
    if (q.filed>=q.signal).any() or q.duplicated(['signal','t']).any():raise ValueError('filing clock')
    q.loc[q.filed.isna(),fields]=np.nan
    return {k:q.pivot(index='signal',columns='t',values=k).sort_index().reindex(columns=tickers)
            .reindex(dates,method='ffill') for k in fields}
