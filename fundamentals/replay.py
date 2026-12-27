"""Predeclared diagnostic experiments. No fits or automatic trading outputs."""
import numpy as np
import pandas as pd
from audit import require
from cashroa.replay import portfolio, paths, run, stats, CUT, GOAL
from .data import METRICS, COMPONENTS, HORIZONS, UNIVERSE, ALL, days

def rank_rows(rows,keys=COMPONENTS):
    complete=rows.dropna(subset=list(keys)).copy()
    ranks=complete[list(keys)].rank(ascending=False,method="average")
    out=[]
    for i,row in ranks.iterrows():
        # Lower ordinal is better. Negate weakest-first ranks for R1's descending comparator.
        out.append(dict(t=complete.at[i,"t"],ranks=row.to_dict(),
                        ratio=tuple(-r for r in sorted(row,reverse=True))))
    return sorted(out,key=lambda x:x["ratio"],reverse=True)

def ic_panel(past,pool):
    df=past[past.t.isin(pool)]
    samples=[]
    for h in HORIZONS:
        y=f"r{h}"
        end=f"exit{h}"
        valid=df[df[y].notna()]
        for key in METRICS:
            a=valid.dropna(subset=[key])[["signal","trade",end,"t","group",key,y]].copy()
            r=a.groupby("signal")[[key,y]].rank()
            residual=r-r.groupby([a.signal,a.group]).transform("mean")
            def corr(v):
                x,b=v[key],v[y]
                return (x*b).groupby(a.signal).sum()/np.sqrt((x*x).groupby(a.signal).sum()*(b*b).groupby(a.signal).sum())
            score=corr(r-r.groupby(a.signal).transform("mean"))
            neutral=corr(residual)
            for d,g in a.groupby("signal"):
                if len(g)<2 or pd.isna(score[d]):continue
                realized=dict(zip(g.t,g[y]))
                def leg(sign):
                    if len(g)<10:return None
                    rows=sorted([dict(t=t,ratio=sign*v) for t,v in zip(g.t,g[key])],key=lambda b:b["ratio"],reverse=True)
                    return sum(w*realized[t] for t,w in portfolio(rows,5).items())
                samples.append(dict(pool=len(pool),h=h,key=key,signal=d,trade=g.trade.iloc[0],exit=g[end].iloc[0],
                                    size=len(g),ic=score[d],within=neutral[d],top=leg(1),bottom=leg(-1)))
    return pd.DataFrame(samples)

def summarize(panel,past):
    out=[]
    for (pool,h,key),g in panel.groupby(["pool","h","key"],sort=False):
        g=g.sort_values("trade")
        early=g[g.exit<=CUT]
        late=g[g.trade>CUT]
        nonoverlap=[]
        until=""
        for row in g.itertuples():
            if row.trade>=until:
                until=row.exit
                nonoverlap.append(row.ic)
        out.append(dict(pool=pool,h=h,key=key,n=len(g),count=int(g["size"].sum()),
                        possible=int(past.loc[past["r"+str(h)].notna(),"signal"].nunique()*pool),
                        ic=g.ic.mean(),within=g.within.mean(),positive=(g.ic>0).mean(),
                        early=early.ic.mean(),late=late.ic.mean(),before=len(early),after=len(late),
                        independent=len(nonoverlap),separate=np.mean(nonoverlap),
                        top=g.top.mean(),bottom=g.bottom.mean(),spread=(g.top-g.bottom).mean()))
    return out

def experiment(px,past,cur):
    core=past[past.t.isin(UNIVERSE)]
    current=rank_rows(cur[cur.t.isin(UNIVERSE)])
    wide=rank_rows(cur)
    def signals(frame,keys=COMPONENTS):
        return {pd.Timestamp(d):rank_rows(g,keys) for d,g in frame.groupby("trade",sort=True)}
    joint=signals(core)
    variants=[(f"三条件 · {n} 家",n,joint,current) for n in (4,5,6)]
    for k in COMPONENTS:
        variants.append((METRICS[k][1]+" · 5 家",5,signals(core,[k]),rank_rows(cur[cur.t.isin(UNIVERSE)],[k])))
    variants.extend([("25 家等权",25,signals(core,[]),rank_rows(cur[cur.t.isin(UNIVERSE)],[])),
                     ("SPY","SPY",joint,current),("扩池三条件 · 5 家",5,signals(past),wide),
                     ("33 家等权",33,signals(past,[]),rank_rows(cur,[]))])
    summaries,transactions,windows,curves=[],[],[],{}
    for label,n,book,now in variants:
        require(n=="SPY" or min(len(now),min(map(len,book.values())))>=n,"候选不足 "+label)
        nav,ledger=run(paths(px,book,n))
        curves[label]=nav
        entries=list(book)
        for (date,rows),record in zip(book.items(),ledger,strict=True):
            for t,w in portfolio(rows,n).items():
                transactions.append(dict(model=label,signal=str(px.index[px.index.get_loc(date)-1].date()),
                                         trade=record["date"],t=t,weight=w))
        annual=[]
        for i,d in enumerate(entries[:-12]):
            end=entries[i+12]
            immediate=nav.at[end]/nav.at[d]-1
            deferred=nav.at[end]/nav.at[entries[i+1]]-1
            segment=nav.loc[d:end]
            annual.append(dict(model=label,entry=str(d.date()),delayed=str(entries[i+1].date()),
                               end=str(end.date()),immediate=immediate,deferred=deferred,
                               dd=float((1-segment/segment.cummax()).max())))
        windows.extend(annual)
        w=pd.DataFrame(annual)
        sub=nav.loc[CUT:]
        summaries.append(dict(label=label,**stats(nav),late=stats(sub/sub.iloc[0]),
                              turn=sum(x["turnover"] for x in ledger),preview=portfolio(now,n),
                              prior=portfolio(book[entries[-1]],n),last=str(entries[-1].date()),
                              annualN=len(w),annualMin=w.immediate.min(),annualBreach=int((w.dd>GOAL).sum()),
                              waitWin=(w.deferred>w.immediate).mean(),waitDiff=(w.deferred-w.immediate).mean()))
    return current,wide,summaries,pd.DataFrame(transactions),pd.DataFrame(windows),pd.DataFrame(curves)

def sensitivity(px,past):
    """Post-hoc diagnosis. Exclude one firm, rerank all others at each historical date."""
    groups=[(pd.Timestamp(d),g.dropna(subset=list(COMPONENTS))) for d,g in
            past[past.t.isin(UNIVERSE)].groupby("trade",sort=True)]
    rows=[]
    for t in sorted(UNIVERSE):
        book={d:rank_rows(g[g.t!=t]) for d,g in groups}
        nav,_=run(paths(px,book,5))
        same={d:[dict(t=k,ratio=0) for k in UNIVERSE if k!=t] for d,_ in groups}
        pool,_=run(paths(px,same,24))
        rows.append(dict(excluded=t,**stats(nav),universe=stats(pool)["cagr"]))
    return rows

def seasonal(hist,start,day):
    """First original FY result after a quarterly signal. Never use that result as an input."""
    rows=[]
    for t in UNIVERSE:
        records=hist[t]
        for x in records:
            if x["form"]!="10-Q" or not start<=x["filed"]<day:continue
            fy=next((p for p in records if p["url"]==x.get("bridgeUrl")),None)
            if not fy or fy["filed"]>=x["filed"]:continue
            final=next((p for p in records if p["form"]=="10-K" and x["filed"]<p["filed"]<=day
                        and 350<=days(p["end"],fy["end"])<=380),None)
            if not final:continue
            if not all(r.get("sales") and r["sales"]>0 for r in [fy,x,final]):continue
            if not fy["salesTag"]==x["salesTag"]==final["salesTag"]:continue
            actual=final["sales"]
            rows.append(dict(t=t,quarter=round(days(x["end"],fy["end"])*4/days(final["end"],fy["end"])),
                             signal=x["filed"],result=final["filed"],annual=fy["sales"],ttm=x["sales"],
                             actual=actual,err=abs(x["sales"]/actual-1),ref=abs(fy["sales"]/actual-1),
                             source=x["url"],baseSource=fy["url"],actualSource=final["url"]))
    df=pd.DataFrame(rows)
    require(set(df.quarter)=={1,2,3},"季报覆盖异常")
    summary=[]
    for q,g in [(0,df),*df.groupby("quarter")]:
        summary.append(dict(q=q,count=len(g),firms=g.t.nunique(),error=g.err.mean(),baseline=g.ref.mean(),
                            win=(g.err<g.ref).mean(),median=g.err.median()))
    return df,summary
