"""Prospective monitor. A later scrape cannot be used at an earlier month-end."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from audit import require
from feeds import digest
from sessions import calendar,month_ends
from .collect import OUT,OLD,DAY,fingerprint

def targets(ready):
    time=pd.Timestamp(ready)
    require(time.tz is not None,"missing timezone")
    sch=calendar().schedule
    ix=sch.index
    closes=sch.close.iloc[month_ends(ix[:-1])]
    i=closes.searchsorted(time,side="right")
    require(i+2<len(closes),"calendar coverage")
    return [str(closes.index[i].date())]+[str(ix[ix.get_loc(d)+1].date()) for d in closes.index[i:i+3]]

def watch():
    root=OUT.parents[2]/"revisions"/"output"
    raw=(root/"history.json").read_bytes()
    meta=json.loads((root/"manifest.json").read_bytes())
    require(meta["outputs"]["history.json"]==digest(raw),"revision history altered")
    src=json.loads(raw)
    dates={x["day"]:x["ready"] for x in src["days"]}
    panel=pd.read_csv(OLD/"panel.csv",usecols=["trade","t","entry"]).dropna()
    op=panel.set_index(["trade","t"]).entry
    records=[]
    for window in src["windows"]:
        for r in window["rows"]:
            ready=dates[r["day"]]
            signal,buy,end1,end2=targets(ready)
            for key in ["sales","eps"]:
                item=r[key]
                coverage="unknown" if None in [r["oldCoverage"],r["coverage"]] else (
                        "changed" if r["oldCoverage"]!=r["coverage"] else "same_count")
                rec={k:r[k] for k in ("t","year","end","previousDay","day","oldUpdated","updated","oldCoverage","coverage","url")}
                rec.update(metric=key,coverageFlag=coverage,ready=ready,signal=signal,buy=buy,
                           end1=end1,end2=end2,**item)
                for h,exitday in enumerate([end1,end2],1):
                    rec["return"+str(h)]=None
                    if exitday>DAY or item["status"] not in ("上调","下调","未变"):continue
                    if (buy,r["t"]) in op and (exitday,r["t"]) in op:
                        rec["return"+str(h)]=op.loc[exitday,r["t"]]/op.loc[buy,r["t"]]-1
                records.append(rec)
    df=pd.DataFrame(records)
    # Observations are not independent trials. Keep only the latest pair per month in this view.
    df["lastPair"]=~df.duplicated(["t","signal","year","end","metric"],keep="last")
    df.to_csv(OUT/"revisions.csv",index=False,encoding="utf-8-sig")
    print("Observations",sorted(dates),df.iloc[-1][["signal","buy","end1","end2"]].to_dict())
    print(df[df.lastPair].status.value_counts().to_dict())

def concentration():
    a=pd.read_csv(OUT/"weights.csv")
    m=a.groupby("trade").agg(eligible=("t","size"),held=("selected","sum"),largest=("ratio","max"))
    for method in ["ratio","equal","inverse"]:
        m[method]=(a.r1*a[method]).groupby(a.trade).sum(min_count=1)
    m["gap"]=m.ratio-m.equal
    v=m.dropna().copy()
    for k in ["ratio","equal"]:
        m["omit_"+k]=(1+v[k]).prod()/(1+v[k])-1
    m.to_csv(OUT/"concentration.csv")
    print("Full months",len(v),"wins",sum(v.gap>0),"median",v.gap.median(),
          "geometric",((1+v[["ratio","equal"]]).prod()-1).to_dict())
    print(m.nlargest(2,"gap").round(5).to_string())
    z=v.drop(index=v.nlargest(2,"gap").index)
    print("post hoc omit two largest positive gaps",((1+z[["ratio","equal"]]).prod()-1).to_dict())

def main():
    watch()
    concentration()
    paths=[p for p in OUT.iterdir() if p.name!="manifest.json" and p.is_file()]
    paths.extend(OUT.parents[1].glob("*.py"))
    paths.extend([OUT.parents[1]/"PLAN.md",OUT.parents[2]/"revisions"/"output"/"history.json"])
    (OUT/"manifest.json").write_text(json.dumps({p.relative_to(OUT.parents[2]).as_posix():fingerprint(p) for p in paths},indent=2),encoding="utf8")
if __name__=="__main__":main()
