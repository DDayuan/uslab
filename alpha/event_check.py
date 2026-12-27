"""Descriptive gap event attribution. Paired date means, not a tradable portfolio."""
from datetime import datetime,timezone
import numpy as np
import pandas as pd
from .tracks import frozen,HERE,save,sha,SOURCE_BATCH
from .signals import technical
from .evaluate import labels,summarize

def states(x):
    low=x['gap']<0
    vol=x['relative_volume']
    repair=x['gap_repair']
    return {name+'_'+tag:low&volume&closed
        for name,volume in [('high',vol>1),('normal_or_low',vol<=1)]
        for tag,closed in [('filled',repair>=1),('open',repair<1)]}

def main():
    out=HERE/'event_results'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True)
    print(out)
    save(out/'lock.json',dict(source=sha(SOURCE_BATCH/'complete.json'),code=sha(HERE/'event_check.py'),
        delay=2,volume='above preceding 20-day median versus at or below',filled='close >= prior close',
        periods=[5,20,40],population='all archived tech gap downs on matched dates'))
    p,u,_,_=frozen()
    op=p['open']
    # Fixed common sample through the last signal with all three exits.
    idx=op.loc['2024':'2025'].index[:-42]
    masks={k:v.loc[idx] for k,v in states(technical(p)).items()}
    rows=[]
    for h in (5,20,40):
        y=labels(op,h,2).loc[idx]
        if (y.isna()&sum(v.astype(int) for v in masks.values()).gt(0)).any().any():
            raise ValueError('unverified exit')
        for tag in ('high','normal_or_low'):
            a,b=masks[tag+'_filled'],masks[tag+'_open']
            daily=pd.DataFrame(dict(filled=y.where(a).mean(axis=1),unfilled=y.where(b).mean(axis=1),
                                    n_filled=a.sum(axis=1),n_unfilled=b.sum(axis=1)))
            daily['diff']=daily.filled-daily.unfilled
            daily.to_csv(out/f'{tag}_{h}.csv')
            paired=daily.dropna()
            rows.append(dict(h=h,volume=tag,paired_days=len(paired),n_filled=paired.n_filled.sum(),
                n_unfilled=paired.n_unfilled.sum(),filled=paired.filled.mean(),unfilled=paired.unfilled.mean(),
                difference=paired['diff'].mean(),diff_2024=paired.loc['2024','diff'].mean(),
                diff_2025=paired.loc['2025','diff'].mean(),hac_t=summarize(daily['diff'],h)['hac_t']))
    table=pd.DataFrame(rows)
    table.to_csv(out/'paired.csv',index=False)
    print(table.round(5).to_string(index=False))
if __name__=='__main__':main()
