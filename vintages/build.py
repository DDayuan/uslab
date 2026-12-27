"""Historical observations only. No order, forecast replacement or portfolio output."""
from decimal import Decimal
import json
import numpy as np
import pandas as pd
from sessions import calendar
from discovery.agent import fingerprint
from discovery.panel import OUT as FIN
from events.collect import OUT as EVENTS
from tech.market import UNIVERSE
from .snapshots import schedule,snapshot
from .archive import OUT,HERE,D,BASE
from sources_lab.public import audit_file

def verify(cond,what):
    if not cond:raise ValueError(what)

def on_or_after(day):
    # Conservative convention: skip entire server commit date.
    ix=calendar().schedule.index
    return ix[ix.searchsorted(pd.Timestamp(day),side="right")].date().isoformat()

def status(row):
    if pd.isna(row.target) or pd.isna(row.consensus):return "missing"
    if not (row["count"]>0):return "coverage_missing"
    if not (row.low<=row.consensus<=row.high):return "range_review"
    if row.metric=="sales" and row.consensus<=0:return "sales_review"
    return "observed"

def delta(a,b):
    if not a or a["status"]!="observed" or b["status"]!="observed":return "missing_or_invalid"
    for k in ("t","metric","target"):
        if a[k]!=b[k]:return "period_mismatch"
    if a["committed"]>=b["committed"]:return "timing"
    if pd.isna(a["year_ago"]) or pd.isna(b["year_ago"]) or a["year_ago"]!=b["year_ago"]:return "base_changed_or_unknown"
    x,y=Decimal(str(a["consensus"])),Decimal(str(b["consensus"]))
    return {"delta":float(y-x),"change":float((y-x)/x) if x>0 else None,
            "countChanged":a["count"]!=b["count"],"prior":a["consensus"],"priorDate":a["date"],
            "priorCount":a["count"],"priorCommit":a["commit"]}

def normalized():
    rows=[]; problems=[]; batches=schedule()
    for i,pair in enumerate(batches):
        try:batch=snapshot(pair)
        except Exception as exc:
            problems.append({"day":pair[0],"error":str(exc)[:150]})
            continue
        for r in batch:
            r["batch"]=i
            r["usableFrom"]=on_or_after(r["committed"][:10])
            r["source"]="https://www.dolthub.com/repositories/post-no-preference/earnings/commits/"+r["commit"]
            r["basis"]="not verified" if r["metric"]=="eps" else "sales"
        rows.extend(batch)
    x=pd.DataFrame(rows).rename(columns={"act_symbol":"t","period_end_date":"target"})
    for col in ["consensus","count","high","low","year_ago"]:x[col]=pd.to_numeric(x[col],errors="raise")
    verify((x.date<=x.committed.str[:10]).all() and (x.usableFrom>x.committed.str[:10]).all(),"future knowledge")
    x["status"]=x.apply(status,axis=1)
    x.loc[x.duplicated(["batch","t","metric","target"],keep=False),"status"]="duplicate"
    x=x.sort_values(["batch","t","metric","target"])
    old={}; revisions=[]
    for r in x.to_dict("records"):
        key=(r["t"],r["metric"],r["target"])
        pair=delta(old.get((r["batch"]-1,*key)),r)
        if isinstance(pair,dict):revisions.append(dict(r,**pair,comparison="matched"))
        else:revisions.append(dict(r,comparison=pair))
        old[(r["batch"],*key)]=r
    months=pd.DataFrame([dict(batch=i,logDay=day,t=t) for i,(day,_) in enumerate(batches) for t in UNIVERSE])
    counts=months.merge(x.groupby(["batch","t"]).size().rename("records").reset_index(),on=["batch","t"],how="left")
    counts.records=counts.records.fillna(0).astype(int)
    counts.to_csv(OUT/"coverage.csv",index=False)
    (OUT/"missing.json").write_text(json.dumps(problems,indent=2),encoding="utf8")
    return pd.DataFrame(revisions)

def issuer_tables():
    ir=json.loads((HERE/"issuer.json").read_bytes())
    daily=pd.read_csv(EVENTS/"ledger.csv")
    inputs=json.loads((EVENTS/"inputs.json").read_bytes())
    verify(fingerprint(EVENTS/"ledger.csv")==inputs["ledger"],"SEC event history")
    verify(fingerprint(FIN/"panel.csv")==inputs["sourcePanel"],"SEC financials")
    facts=pd.read_csv(FIN/"panel.csv").drop_duplicates(["t","end","filed"])
    ts=[]
    for r in ir["tsla_sell_side"]:
        e=daily[(daily.t=="TSLA")&(daily.report==r["event"])]
        verify(len(e)==1 and r["published"]<r["event"],"TSLA release")
        z=facts[(facts.t=="TSLA")&(facts.end==str(pd.Period(r["target"],freq="Q").end_time.date()))]
        if len(z) and z.iloc[0].form=="10-Q":
            verify(z.iloc[0].periodSales==r["actual_revenue_millions"]*1e6,"TSLA SEC vs IR")
        ts.append(dict(r,eventSource=e.iloc[0].url,actualSource=ir["tsla_actual_source"],
            actualSourceDate=ir["tsla_actual_source_date"],salesGap=r["actual_revenue_millions"]/r["revenue_millions"]-1))
    nv=[]
    for r in ir["nvda_management"]:
        q=r["guide_revenue_millions"]; width=r["relative_band"]
        a=dict(r,low=q*(1-width),high=q*(1+width))
        e=daily[(daily.t=="NVDA")&(daily.report==r["published"])]
        verify(len(e)==1,"NVDA release")
        if r["actual_end"]:
            v=facts[(facts.t=="NVDA")&(facts.end==r["actual_end"])].sort_values("filed").iloc[0]
            verify(v.form=="10-Q" and v.filed>r["published"] and pd.notna(v.periodSales),"NVDA SEC quarter")
            a.update(actual_millions=v.periodSales/1e6,actualSource=v.url,actualFiled=v.filed,
                     gapVsMidpoint=v.periodSales/1e6/q-1)
        nv.append(a)
    pd.DataFrame(ts).to_csv(OUT/"tsla_consensus.csv",index=False)
    pd.DataFrame(nv).to_csv(OUT/"nvda_guidance.csv",index=False)

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    issuer_tables()
    d=normalized()
    d.to_csv(OUT/"quarterly.csv",index=False)
    matched=d[d.comparison=="matched"]
    matched.to_csv(OUT/"revisions.csv",index=False)
    print("months",d.date.nunique(),d.date.min(),d.date.max(),"rows",len(d),d.t.nunique())
    print(d.status.value_counts().to_dict(),d.comparison.value_counts().to_dict())
    print("revisions",matched.groupby("metric").size().to_dict(),"coverage shifts",sum(matched.countChanged))
    print(d[(d.date==d.date.max())&d.t.isin(["NVDA","TSLA","GOOGL"])&(d.period=="Current Quarter")][["t","target","metric","consensus","count","prior","change","comparison"]].to_string(index=False))
    print((OUT/"missing.json").read_text()[:390])
if __name__=="__main__":main()
