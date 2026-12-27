"""Candidate event links only. Do not treat unclassified EPS as GAAP."""
import json
import pandas as pd
from .build import verify, FIN, EVENTS, OUT, UNIVERSE, fingerprint, HERE
from discovery.collect import BASE,readfile,urls
from discovery.panel import DAY

def split_dates():
    out={}
    for t,(_,_,cik) in UNIVERSE.items():
        a=json.loads(readfile(BASE/DAY,t+".y",urls(t,cik,"y")))["chart"]["result"][0]
        out[t]=[str(pd.Timestamp(r["date"],unit="s",tz="UTC").tz_convert("America/New_York").date())
                for r in a.get("events",{}).get("splits",{}).values()]
    return out

def link():
    d=pd.read_csv(OUT/"quarterly.csv")
    a=pd.read_csv(FIN/"panel.csv")
    f=a[a.t.isin(UNIVERSE)&a.filed.notna()].sort_values("filed").drop_duplicates(["t","end"])
    f=f[f.end>="2023-02-01"]
    e=pd.read_csv(EVENTS/"ledger.csv")
    s=split_dates()
    ir=json.loads((HERE/"issuer.json").read_bytes())
    tesla={str(pd.Period(r["target"],freq="Q").end_time.date()):r["event"] for r in ir["tsla_sell_side"]}
    out=[]
    for q in f.itertuples():
        candidates=e[(e.t==q.t)&(e.report>q.end)&(e.report<=q.filed)&(e.filed<=q.filed)].sort_values("report")
        row=dict(t=q.t,end=q.end,form=q.form,filed=q.filed,sec=q.url,markers=len(candidates))
        out.append(row)
        if q.t=="TSLA" and q.end in tesla:
            candidates=candidates[candidates.report==tesla[q.end]]
            row["markerCheck"]="Tesla IR and SEC"
            verify(len(candidates)==1,"verified Tesla date missing")
        else:
            row["markerCheck"]="single SEC marker required"
        if len(candidates)!=1:
            row["status"]="ambiguous_or_missing_8K"
            continue
        marker=candidates.iloc[0]
        row.update(marker=marker.report,source8K=marker.url)
        if marker.report!=marker.filed:
            row["status"]="timing_review"
            continue
        v=d[(d.t==q.t)&(d.target.str[:7]==q.end[:7])&(d.usableFrom<marker.report)&(d.status=="observed")]
        if v.target.nunique()!=1:
            row["status"]="no_unique_target_month"
            continue
        both=v.groupby("date").metric.nunique()
        if not (both==2).any():
            row["status"]="no_paired_snapshot"
            continue
        latest=both[both==2].index.max()
        eps=v[(v.date==latest)&v.metric.eq("eps")].iloc[0]
        rev=v[(v.date==latest)&v.metric.eq("sales")].iloc[0]
        if any(latest<dt<=marker.report for dt in s[q.t]):
            row["status"]="split_review"
            continue
        row.update(status="candidate",target=eps.target,observation=latest,
                   usableFrom=max(eps.usableFrom,rev.usableFrom),epsUnknownBasis=eps.consensus,epsN=eps["count"],
                   salesEstimate=rev.consensus,salesN=rev["count"],epsCommit=eps.commit,salesCommit=rev.commit)
        if q.form=="10-Q" and pd.notna(q.periodSales):row.update(secQuarterSales=q.periodSales)
    b=pd.DataFrame(out)
    z=b[b.status=="candidate"]
    verify((z.usableFrom<z.marker).all() and (z.observation<z.usableFrom).all(),"timestamp mismatch")
    b.to_csv(OUT/"event_candidates.csv",index=False)
    print(b.status.value_counts().to_dict(),z.t.nunique(),z.secQuarterSales.notna().sum())
    print(z[z.t=="NVDA"][["end","marker","observation","salesEstimate","secQuarterSales"]].tail(3))
if __name__=="__main__":link()
