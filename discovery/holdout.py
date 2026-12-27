"""Replay the single frozen hypothesis. This module cannot select a new task."""
import json
import numpy as np
import pandas as pd
from audit import require,dates
from validation.run import summary,icstats,COMPONENTS
from risklab.sources import SYMBOLS
from cashroa.replay import run,stats
from sessions import calendar
from .collect import BASE,readfile,urls
from .panel import DAY
from .research import OUT,KEY,CUT,data,evaluate

def history(d,universe):
    sessions=calendar().sessions_in_range("2025-01-01",DAY)
    closes={}
    coverage=pd.read_csv(OUT/"coverage.csv").set_index("t")
    for t in universe:
        raw=readfile(BASE/DAY,t+".y",urls(t,int(coverage.at[t,"cik"]),"y"))
        a=json.loads(raw)["chart"]["result"][0]
        closes[t]=pd.Series(a["indicators"]["adjclose"][0]["adjclose"],
                            index=dates(a["timestamp"],"America/New_York")).reindex(sessions)
    p=pd.DataFrame(closes)
    # Intraday ordering only. Date labels are not timestamps of real fills.
    p.index=p.index+pd.Timedelta(hours=16)
    op=d.pivot(index="trade",columns="t",values="entry").reindex(columns=universe)
    op.index=pd.to_datetime(op.index)+pd.Timedelta(hours=9,minutes=30)
    return pd.concat([p,op]).sort_index()

def legs(prices,mask):
    result=[]
    reb=pd.to_datetime(mask.index)+pd.Timedelta(hours=9,minutes=30)
    require(len(reb)==len(pd.period_range(reb[0],reb[-1],freq="M")),"missing rebalance")
    for i,start in enumerate(reb):
        active=mask.iloc[i].to_numpy(bool)
        require(active.any(),"empty portfolio")
        w=active.astype(float)/active.sum()
        stop=reb[i+1] if i+1<len(reb) else prices.index[-1]
        p=prices.loc[start:stop,mask.columns[active]]
        require(p.index[0]==start and p.index[-1]==stop and np.isfinite(p).all().all() and (p>0).all().all(),"missing held prices")
        rel=(p/p.iloc[0]).to_numpy()
        end=np.zeros_like(w)
        end[active]=rel[-1]*w[active]
        result.append((p.index,w,rel@w[active],end))
    return result

def replay(d,obs,best):
    p=history(d,sorted(obs.t.unique()))
    tables=[]; paths={}; tx=[]; masks={}
    for k in [best,"weak"]:
        pivot=obs[obs.key==k].pivot(index="buy",columns="t",values="decile").reindex(columns=p.columns)
        masks[k]=pivot==10
        if k==best:masks["eligible"]=pivot.notna()
        else:require(masks["eligible"].equals(pivot.notna()),"unmatched stocks")
    for k,mask in masks.items():
        book=legs(p,mask)
        for cost in [0.,.001]:
            v,trades=run(book,cost=cost)
            tables.append(dict(key=k,cost=cost,avgN=mask.sum(axis=1).mean(),**stats(v)))
            paths[k+"_"+str(cost)]=v
            tx.extend(dict(key=k,cost=cost,**x) for x in trades)
    pd.DataFrame(paths).to_csv(OUT/"nav.csv")
    pd.DataFrame(tx).to_csv(OUT/"turnover.csv",index=False)
    results=pd.DataFrame(tables)
    results.to_csv(OUT/"portfolios.csv",index=False)
    print(results[["key","cost","avgN","gain","cagr","dd","breaches"]].round(5).to_string(index=False))

def main():
    d,tasks,best=data(locked=True)
    d=d[d.trade.notna()&(d.trade>CUT)].copy()
    d["weak"]=d[tasks[best]["spec"]["weak"]].where(d[best].notna())
    names={best:best,"weak":"weak",**{k:k for k in COMPONENTS}}
    for pool,g in [("wide",d),("original",d[d.t.isin(SYMBOLS)])]:
        ic,obs,s=evaluate(g,names)
        ic.to_csv(OUT/(pool+"_monthly.csv"),index=False)
        s.to_csv(OUT/(pool+"_metrics.csv"),index=False)
        obs.to_csv(OUT/(pool+"_scores.csv"),index=False)
        dup=obs.pivot(index=["signal","t"],columns="key",values="z").groupby(level=0).corr(method="spearman").groupby(level=-1).mean()
        dup.to_csv(OUT/(pool+"_overlap.csv"))
        a=s[(s.stage=="neutral")&(s.metric=="rankIC")&s.key.isin([best,"weak"])]
        print(pool,a[["key","h","mean","icir","annual","hacT","n","avgNames","first","last"]].round(5).to_string(index=False))
        diffs=[]
        for h in (1,2):
            pair=ic[(ic.h==h)&(ic.stage=="neutral")&ic.key.isin([best,"weak"])].pivot(index="buy",columns="key",values="rankIC")
            require(not pair.isna().any().any(),"unpaired comparisons")
            diffs.append(dict(h=h,**icstats(pair[best]-pair.weak,h)))
        pd.DataFrame(diffs).to_csv(OUT/(pool+"_paired.csv"),index=False)
        print("paired",[(x["mean"],x["hacT"]) for x in diffs])
        if pool=="wide":replay(d,obs[obs.key.isin([best,"weak"])],best)
    # The existing public API is pinned to the original research universe.
    from validation.api import evaluate_factor
    x,_,_=data(locked=True)
    payload=x[x.t.isin(SYMBOLS)][KEY+[best]].dropna().rename(columns={best:"value"})
    report=evaluate_factor(payload)
    scores=report["monthly"]
    report=summary(scores[(scores.buy>CUT)&(scores.key=="candidate")&(scores.h<=2)],{"candidate":best})
    report.to_csv(OUT/"original_api_metrics.csv",index=False)
    print("API",report[(report.metric=="rankIC")&(report.stage=="neutral")][["h","mean","hacT","n","avgNames"]])

if __name__=="__main__":main()
