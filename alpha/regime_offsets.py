"""Reconstruct frozen expert scores and check all 20 rebalance offsets.

Run after python -m alpha.regime_2026. No search for a best offset.
"""
import numpy as np
import pandas as pd

from .regime_2026 import (END, OUTPUT, H, ANCHORS, LEGACY, SEEDS, inputs,
                          basket, period_days, tracks, predict, support)
from .family_run import verify, read
from .evaluate import summarize

def main():
    folder=OUTPUT/END
    print('receipt',verify(folder))
    h=pd.read_csv(folder/'periods.csv')
    n=pd.read_csv(folder/'metrics.csv')
    r=pd.read_csv(folder/'rolling.csv',index_col='signal',parse_dates=['signal','exit'])

    p,_,data,op,_,_=inputs()
    ranges=period_days(op.index)
    ok=support(p,data)
    style=tracks(p)
    masks={'trend':ok&style['continuation'],'pullback':ok&style['reversal']}
    prior=read(folder/'audit.json')
    records=[]
    def rotation(name,seed,scores):
        for half in ('H1','H2'):
            for off in range(H):
                idx=ranges[half][off:]
                summ,legs,_=basket(op,scores,idx,seed!=0)
                assert np.isclose(np.prod([1+x['net'] for x in legs])-1,summ['gain'])
                if off==0:
                    ref=n[(n.span==half)&(n.seed==seed)&(n.model==name)].iloc[0]
                    assert abs(ref.gain-summ['gain'])<1e-12
                records.append(dict(half=half,offset=off,model=name,seed=seed,start=summ['start'],end=summ['end'],periods=len(legs),gain=summ['gain'],dd=summ['dd']))
    for k,v in masks.items():rotation(k,0,v.astype(float).where(v))
    for seed in SEEDS:
        s,parts,a=predict(p,data,LEGACY,seed,False,ranges['YTD'])
        ref=next(x['audit'] for x in prior if x['name']==LEGACY and x['seed']==seed)
        assert ref==a
        rotation('trend_10',seed,s)
        rotation('pullback_10',seed,parts['reversal'])
    o=pd.DataFrame(records)
    print(o.groupby(['half','periods']).size())
    for half in ('H1','H2'):
        t=o[o.half==half].pivot_table(index='offset',columns='model',values='gain',aggfunc='median')
        print(half,'up better',sum(t.trend>t.pullback),'expert better',sum(t.trend_10>t.pullback_10))
        print(t.agg(['min','median','max']).round(4))
        print('differences', (t.trend-t.pullback).median(), (t.trend_10-t.pullback_10).median())
        a,b=ANCHORS[half]
        x=r[(r.index>=a)&(r.exit<=b)]
        print('t stats',[(k,summarize(x[k],20)['hac_t']) for k in ('gap','same_industry_gap')])
        print('average wins', x.gap.gt(0).sum(),x.gap.lt(0).sum())
    print('compounding check ',(h.assign(v=1+h.net).groupby(['span','model','seed']).v.prod()-1-n.set_index(['span','model','seed']).gain).abs().max())
    target=OUTPUT/'analysis'
    target.mkdir(exist_ok=True)
    o.to_csv(target/'offsets.csv',encoding='utf-8-sig',index=False)
    names={'pool':'合格池等权','trend':'趋势组等权','pullback':'回调组等权','trend_10':'趋势专家前十','pullback_10':'回调专家前十','price_14':'全池量价14项','constrained_4family':'受限四族','unconstrained_4family':'自由四族','interaction':'受限四族＋估值动量交互','evolved_4family':'受限四族＋Qwen替换'}
    sp={'H1':'上半年','H2':'下半年重新起算','YTD':'年初连续调仓'}
    med=n.groupby(['model','span'])[['gain','dd','rank_ic']].median()
    tab=pd.DataFrame(index=list(names))
    for half in sp:
        for col,title,mult in [('gain','收益%',100),('dd','最大回撤%',100),('rank_ic','Rank IC',1)]:
            tab[sp[half]+title]=med[col].unstack()[half]*mult
    tab.rename(index=names).round(5).to_csv(target/'comparison.csv',index_label='分组或模型（组内IC不能跨组比较）',encoding='utf-8-sig')
    daily=h.pivot_table(index=['span','entry','exit'],columns='model',values='net',aggfunc='median').reindex(columns=list(names))*100
    daily=daily.reset_index()
    daily['span']=daily.span.map(sp)
    daily.rename(columns={**names,'span':'收益率单位为%','entry':'入场日','exit':'离场日'}).round(5).to_csv(target/'periods.csv',index=False,encoding='utf-8-sig')
    comparison=o.pivot_table(index=['half','offset','start','end','periods'],columns='model',values='gain',aggfunc='median').mul(100).reset_index()
    comparison['half']=comparison.half.map(sp)
    comparison.rename(columns={**names,'half':'收益率单位为%','offset':'起点顺延交易日','start':'起始','end':'结束','periods':'完整持有期数'}).round(5).to_csv(target/'rotation.csv',index=False,encoding='utf-8-sig')
    print(tab.round(2).to_string())

if __name__ == '__main__':
    main()
