"""No eval, source code, file names or new formula parameters from the model."""
import math

def proposal(idea):
    if (set(idea)!={'parent','window','mechanism'} or idea['parent']!='A006'
        or idea['window']!=60 or not isinstance(idea['mechanism'],str)
        or not idea['mechanism'].strip()):
        raise ValueError('only registered A006 -> A006L allowed')
    return idea

def aggregate(rows):
    models={'base','base_10','base_60'}
    out={}
    for row in rows:
        if row['section']!='full' or row['model'] not in models:continue
        if (float(row['cost']),int(row['h']),int(row['d']))!=(.001,20,2):continue
        model=row['model']
        if model in out:raise ValueError('duplicate')
        v={k:float(row[k]) for k in ('rank_ic','net_ir','dd','periods')}
        if not all(map(math.isfinite,v.values())):raise ValueError('invalid')
        out[model]=v
    if set(out)!=models:raise ValueError('incomplete')
    return out
