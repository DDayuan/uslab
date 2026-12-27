"""Local, self-contained daily view."""
import json
from pathlib import Path
from .data import ROOT,sha
from sessions import completed
import pandas as pd

NAMES=dict(ROC20='20日反向动量',ROC60='60日反向动量',ROC120='120日反向动量',
 MA20_120='短长均价比',STD60='价格离散度',BETA60='趋势斜率',RSQR60='趋势拟合度',
 RESI60='偏离趋势线',RSV60='区间位置',MAX20='盘中高点回落',VMA20_120='短长成交量比',
 VSTD60='量能离散度',CORR60='价量相关',WVMA60='波动加权量离散度',
 quality='现金回报',growth='销售增长',marginChange='利润率变化',
 earningsYield='盈利收益率',fcfYield='自由现金流收益率')

def effects(row):
    values={k:row.get('effect_'+k) for k in NAMES}
    pairs=[(k,v) for k,v in values.items() if pd.notna(v)]
    return ' · '.join(f'{NAMES[k]} {v:+.3f}' for k,v in sorted(pairs,key=lambda a:-abs(a[1]))[:2])

def records(frame):
    return json.loads(frame.to_json(orient='records',force_ascii=False))

def dashboard(root=ROOT):
    daily=root/'alpha/output/daily'
    bundles=sorted(daily.glob('????-??-??/summary.json'))
    payload=dict(expected=completed(),rows=[],names=NAMES,old=[],metrics=[],checks=[])
    if bundles:
        folder=bundles[-1].parent
        info=json.loads(bundles[-1].read_bytes())
        csv=folder/'ranking.csv'
        proof=root/'cache/discovery/daily'/folder.name/'verified.json'
        if (folder.name!=info['day'] or info['day']>payload['expected']
            or sha(csv)!=info['ranking'] or sha(proof)!=info['source']):
            raise ValueError('invalid snapshot')
        rows=pd.read_csv(csv,keep_default_na=False,na_values=[''])
        if not rows.signal.eq(info['day']).all() or rows.t.duplicated().any():
            raise ValueError('invalid dates')
        rows['why']=rows.apply(effects,axis=1)
        payload.update(info=info,rows=records(rows))
    old=root/'fundamentals/preview/companies.csv'
    if old.is_file():
        frame=pd.read_csv(old)
        payload['old']=records(frame[['t','signal','position','business','failure','quality','growth','value']])
    checks=root/'validation/output/20261219T120508111705/summary.csv'
    if checks.is_file():
        payload['checks']=records(pd.read_csv(checks).query("stage=='increment' and metric=='rankIC' and h==1"))
    history=sorted(daily.glob('????-??-??/comparison.csv'))
    if history:
        payload['metrics']=records(pd.read_csv(history[-1]))
    return payload

def render(payload):
    template=(ROOT/'fundamentals/dashboard.html').read_text('utf8')
    return template.replace('__PAYLOAD__',json.dumps(payload,ensure_ascii=False,allow_nan=False).replace('<',r'\u003c'))
