"""Paper expressions evaluated in share units known at each signal."""
from functools import lru_cache
import numpy as np
import pandas as pd
from .factors import catalog
from .language import parse,evaluate

@lru_cache
def originals():
    return {r['id']:parse(r['formula']) for r in catalog()[:101] if r.get('engine')=='paper_dsl_v1'}

def panels(p):
    """Rebase all price/volume history only through the split known by the signal.
    Each regime recalculates prior ranks for its own signals. Returns use total returns.
    """
    unit=p['volume_unit']
    close=p['close']
    ret=close/close.shift()-1
    breaks=np.flatnonzero(unit.ne(unit.shift()).any(axis=1))
    for i,j in zip(breaks,[*breaks[1:],len(unit)]):
        # Longest dependency in this fixed list is 250 returns.
        s=slice(max(0,i-251),j)
        base=unit.iloc[i]
        x={k:(p[k].iloc[s]/p['price_scale'].iloc[s]).div(base,axis=1)
           for k in ('open','close','high','low')}
        x.update(volume=p['volume'].iloc[s].mul(base,axis=1),returns=ret.iloc[s])
        yield unit.index[i:j],x

def library(p,ids=None):
    ids=list(originals()) if ids is None else list(ids)
    blocks={k:[] for k in ids}
    for dates,x in panels(p):
        memo={}
        for k in ids:
            blocks[k].append(evaluate(originals()[k],x,memo).loc[dates])
    return {k:pd.concat(v) for k,v in blocks.items()}
