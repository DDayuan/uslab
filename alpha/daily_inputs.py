"""One immutable receipt set per completed NYSE session."""
import json
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from discovery.collect import BASE, fetch, urls
from discovery.panel import inputs, fd
from .data import members, load, sha, COVER, IND
from feeds import save

def collect(day):
    u=members('tech')
    path=BASE/'daily'/day
    path.mkdir(parents=True,exist_ok=True)
    registry={t:(r['name'],r.sector,r.cik) for t,r in u.iterrows()}
    retry=path/'retry.json'
    failed=json.loads(retry.read_bytes()) if retry.exists() else []
    if failed and not (path/'verified.json').exists():
        # Keep rejected receipts for audit. Only refresh failed companies.
        from uuid import uuid4
        archive=path/'rejected'/uuid4().hex
        archive.mkdir(parents=True)
        for t in u.index.intersection(failed):
            for file in path.glob(t+'.*'):
                file.rename(archive/file.name)
    def grab(item):
        t,k=item
        key=t+'.'+k
        fetch(path,key,urls(t,registry[t][2],k))
        meta=key+'.meta'
        return meta,json.loads((path/meta).read_bytes())
    with ThreadPoolExecutor(6) as pool:
        receipts=dict(pool.map(grab,[(t,k) for t in u.index for k in ('y','sa','sec')]))
    lock=dict(day=day,inputs=receipts,industry=sha(IND),coverage=sha(COVER))
    proof=path/'verified.json'
    if proof.exists() and json.loads(proof.read_bytes())!=lock:
        raise ValueError('changed daily receipts')
    p,_=load(u,batch=(day,path,receipts))
    ix=p['close'].index
    if str(ix[-1].date())!=day:raise ValueError(day)
    rows=[]
    errors={}
    for t in u.index:
        try:
            obs,_=inputs(path,dict(t=t,cik=registry[t][2]),ix,registry,asof=day)
            if obs[-1]['signal']!=day:raise ValueError('missing day')
            rows.extend(obs)
        except Exception as exc:
            errors[t]=str(exc)[:120]
    if errors:
        save(retry,errors)
        raise ValueError(errors)
    q=fd.indicators(pd.DataFrame(rows)).sort_values(['signal','t'])
    if not (q.filed.isna()|(q.filed<q.signal)).all():raise ValueError('future filing')
    save(proof,lock)
    if failed:save(retry,{})
    return p,u,q,proof
