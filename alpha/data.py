"""Frozen USLab historical cohort. Never infer a missing session or use future returns for selection."""
import json
import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from discovery.collect import BASE, urls, readfile
from discovery.panel import OUT, DAY
from audit import dates
from sessions import calendar
from tech.market import UNIVERSE

ROOT=Path(__file__).resolve().parents[1]
IND=ROOT/'events'/'output'/DAY/'industry.csv'
SOURCE=OUT/'sources.json'
COVER=OUT/'coverage.csv'
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def members(pool):
    if pool not in ('pilot','tech'):
        raise ValueError(pool)
    c=pd.read_csv(COVER).query('ok == True')
    u=pd.read_csv(IND).merge(c[['t','cik','name']],on=['t','cik'],validate='one_to_one')
    u=u.set_index('t').sort_index()
    u['core']=u.index.isin(UNIVERSE)
    u['basis']=np.select([u.sector.eq('Information Technology'),u.industry.isin(
        ['Interactive Media & Services','Internet Retail','Internet & Direct Marketing Retail']),u.core],
        ['IT','interactive / internet retail','original 25'],'')
    if u.core.sum()!=25:
        raise ValueError('core coverage changed')
    u['snapshot_only']=DAY
    return u.loc[u.core if pool=='pilot' else u.basis.ne('')]

def checked(x,other):
    # Same price discrepancy rule as vintages.daily. Never fill from another source.
    return x.where((x>0)&(other>0)&((x/other-1).abs()<=.001))

def volume_units(ix,events):
    """Undo archive-wide split volume scaling after the signal date."""
    unit=pd.Series(1.,index=ix)
    count=0
    for e in events:
        day=dates([e['date']],'America/New_York')[0]
        if day<ix[0]:continue
        if day<=ix[-1] and day not in ix:raise ValueError('split off-calendar')
        count+=int(day<=ix[-1])
        unit.loc[ix<day]*=e['denominator']/e['numerator']
    return unit,count

def load(u,*,with_scale=False,batch=None):
    day,root,receipts=batch if batch is not None else (DAY,BASE/DAY,json.loads(SOURCE.read_bytes())['inputs'])
    ix=calendar().sessions_in_range('2022-03-07',day)
    arrays={}
    audit=[]
    for t,r in u.iterrows():
        def get(k):
            key=t+'.'+k
            meta=key+'.meta'
            if json.loads((root/meta).read_bytes())!=receipts[meta]:
                raise ValueError('changed input '+key)
            return json.loads(readfile(root,key,urls(t,r.cik,k)))
        a=get('y')['chart']['result'][0]
        if a['meta']['symbol']!=t or a['meta']['currency']!='USD':
            raise ValueError(t)
        p=pd.DataFrame(a['indicators']['quote'][0],index=dates(a['timestamp'],'America/New_York'))
        p['adj']=a['indicators']['adjclose'][0]['adjclose']
        p=p.reindex(ix)
        s=pd.DataFrame(get('sa')['data'])
        s=s.set_index(pd.to_datetime(s.t)).reindex(ix)
        out=pd.DataFrame(index=ix)
        scale=p.adj/p.close
        if with_scale:
            out['price_scale']=scale.where(scale>0)
        # Independent adjustment series can have different base levels. Compare returns.
        valid=checked(p.adj/p.adj.shift(),s.a/s.a.shift()).notna()
        valid.iloc[0]=p.adj.iloc[0]>0 and s.a.iloc[0]>0
        for k in ['open','close','high','low']:
            out[k]=checked(p[k],s[k[0]]).where(valid)*scale
        out['volume']=p.volume.where((p.volume>0)&(s.v>0))
        out['second']=s.v.where(out.volume.notna())
        out['volume_unit'],split_count=volume_units(ix,a.get('events',{}).get('splits',{}).values())
        # Volume is vendor-specific. Report disagreement instead of averaging or scaling.
        audit.append(dict(t=t,**out.isna().sum().to_dict(),
            volume_unequal=int((p.volume!=s.v).sum()),
            max_volume_gap=float((p.volume/s.v-1).abs().max()),
            splits=split_count))
        arrays[t]=out
    x=pd.concat(arrays,axis=1)
    return {k:x.xs(k,axis=1,level=1) for k in out},pd.DataFrame(audit)

if __name__=='__main__':
    for pool in ['pilot','tech']:
        u=members(pool)
        p,d=load(u)
        print(pool,len(u),p['open'].shape,d.sum(numeric_only=True))
        print(d.nlargest(4,'max_volume_gap').to_string(index=False))
        print(d.loc[d.open.gt(0),['t','open']].values.tolist())
