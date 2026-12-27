"""Persist compact history across local sessions. Never include other validation sections."""
import json
from .language import parse

from .signals import TECH,REPORTS
FIELDS=TECH|{k.lower() for k in REPORTS}|{'parent'}

def signature(expr):
    def norm(t):
        if not isinstance(t,tuple):return t
        op,*args=t
        children=[norm(a) for a in args]
        if op in ('*','+'):children.sort(key=repr)
        if op in {'ts_rank','mean','decay_linear','delta','stddev','ts_min','ts_max','correlation','delay'}:
            children[-1]='window'
        return (op,*children)
    return norm(parse(expr,FIELDS))

def check_idea(idea,previous,descriptions):
    clean=lambda s:''.join(s.casefold().split()).strip('。，.,')
    flags=[]
    text=clean(idea['hypothesis'])
    if not text or text in {clean(s) for s in descriptions}:flags.append('copied mechanism')
    if any(text==clean(r['hypothesis']) for r in previous):flags.append('repeated hypothesis')
    if any(signature(idea['formula'])==signature(r['formula']) for r in previous):
        flags.append('repeated structure')
    return flags

def history(trials):
    kept=[]
    for t in trials:
        idea=t['idea']
        result=t['result']
        row={k:idea[k] for k in ('parent','formula','hypothesis')}
        row['status']=result.get('status','unknown')
        row['validation']={k:{m:value[m] for m in ('rank_ic','net_ir','dd') if m in value}
            for k,value in result.get('summary',{}).items() if k in ('original','base','evolved')}
        kept.append(row)
    return kept

def read_trials(directory):
    records=[]
    for file in sorted(directory.glob('*/result.json')):
        records+=json.loads(file.read_bytes())['trials']
    return records

def read_history(directory):
    return history(read_trials(directory))

def merge(registry,trials,descriptions):
    records={r['id']:r for r in registry}
    previous=[]
    for t in trials:
        r=t['result']
        if 'id' in r and r['id'] not in records:
            flags=check_idea(t['idea'],previous,descriptions)
            records[r['id']]=dict(r,audit=flags,promoted=False,
                review_status='failed novelty review' if flags else 'human review required')
        previous.append(t['idea'])
    return list(records.values())
