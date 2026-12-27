"""Build event observations without reading consensus or forward returns."""
import json
import numpy as np
import pandas as pd
from sessions import calendar,month_ends
from discovery.collect import urls
from audit import dates,require
from .collect import OUT,OLD,CACHE,ROOT,DAY,readfile,filing_url,universe,save,fingerprint

def event_bounds(report,filing,accepted,sch):
    ts=pd.Timestamp(accepted)
    if ts.tz is None or report!=filing or str(ts.tz_convert("America/New_York").date())!=filing:
        return None
    prev=sch.index.searchsorted(pd.Timestamp(report))-1
    last=sch.open.searchsorted(ts,side="right")
    return (prev,last) if prev>=0 and last<len(sch) else None

def prices(rows,ix):
    stocks={}
    receipts=json.loads((OLD/"sources.json").read_bytes())
    require(fingerprint(OLD/"panel.csv")==receipts["panel"],"panel checksum")
    for r in rows.itertuples():
        for key in ["y","sa"]:
            name=r.t+"."+key
            meta=json.loads((ROOT/(name+".meta")).read_bytes())
            require(meta==receipts["inputs"][name+".meta"],"different vintage")
            body=readfile(ROOT,name,urls(r.t,r.cik,key))
            if key=="y":a=json.loads(body)["chart"]["result"][0]
        p=pd.Series(a["indicators"]["adjclose"][0]["adjclose"],
                    index=dates(a["timestamp"],"America/New_York")).reindex(ix)
        p.loc[p.index<r.first]=np.nan
        require(p.loc[r.first:].gt(0).all(),"unverified close "+r.t)
        stocks[r.t]=p
    return pd.DataFrame(stocks)

def event_list(r):
    obj=json.loads(readfile(CACHE,r.t,[filing_url(r.cik)]))
    require(int(obj["cik"])==r.cik,"wrong SEC issuer")
    src=pd.DataFrame(obj["filings"]["recent"])
    return src[(src.form=="8-K")&src["items"].str.split(",").map(lambda v:"2.02" in [i.strip() for i in v])&
               src.filingDate.between("2022-03-07",DAY)].itertuples()

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rows=universe()
    sch=calendar().schedule.loc["2022-03-07":DAY]
    ix=sch.index
    months=ix[month_ends(ix)]
    px=prices(rows,ix)
    records=[]
    missing=json.loads((CACHE/"failures.json").read_bytes())
    rows["submissions"]=~rows.t.isin(missing)
    rows.to_csv(OUT/"industry.csv",index=False)
    for r in rows[rows.submissions].itertuples():
        peers=rows.loc[(rows.industry==r.industry)&(rows.t!=r.t),"t"].tolist()
        for e in event_list(r):
            url=f"https://www.sec.gov/Archives/edgar/data/{r.cik}/{e.accessionNumber.replace('-','')}/{e.primaryDocument}"
            rec=dict(t=r.t,industry=r.industry,report=e.reportDate,filed=e.filingDate,accepted=e.acceptanceDateTime,
                     accession=e.accessionNumber,url=url,status="timing_or_window")
            records.append(rec)
            bounds=event_bounds(e.reportDate,e.filingDate,e.acceptanceDateTime,sch)
            if not bounds:continue
            start,stop=bounds
            ret=px.iloc[stop]/px.iloc[start]-1
            others=ret[peers].dropna()
            rec.update(before=str(ix[start].date()),ready=str(ix[stop].date()),reaction=ret[r.t],
                       peers=len(others),peerList=" ".join(others.index))
            if others.empty or not np.isfinite(ret[r.t]):
                rec["status"]="no_peer_or_price"
                continue
            rec.update(benchmark=others.mean(),relative=ret[r.t]-others.mean())
            j=months.searchsorted(ix[stop])
            if j==0 or j>=len(months):
                rec["status"]="incomplete_month"
                continue
            y=px.loc[months[j-1]:months[j],r.t]
            vol=y.pct_change(fill_method=None).iloc[1:].std() if y.notna().all() else np.nan
            rec.update(signal=str(months[j].date()),vol=vol)
            rec["status"]="eligible" if np.isfinite(vol) and vol>0 else "risk_missing"
    a=pd.DataFrame(records).sort_values(["t","accepted","accession"])
    ok=a.status.eq("eligible")
    a.loc[a[ok].duplicated(["signal","t"],keep="last").loc[lambda v:v].index,"status"]="superseded"
    a=a.merge(pd.read_csv(OLD/"panel.csv",usecols=["signal","t","trade"]),
              on=["signal","t"],how="left",validate="many_to_one")
    a.loc[a.status.eq("eligible")&a.trade.isna(),"status"]="outside_verified_panel"
    a.to_csv(OUT/"ledger.csv",index=False)
    sub=a[a.status=="eligible"]
    require(not sub.duplicated(["signal","t"]).any(),"duplicate event")
    require(sub.trade.notna().all() and (sub.ready<=sub.signal).all() and (sub.signal<sub.trade).all(),"event sequence")
    sub.to_csv(OUT/"signals.csv",index=False)
    save(OUT/"inputs.json",dict(failures=missing,receipts={p.name:json.loads(p.read_bytes()) for p in CACHE.glob("*.meta")},
             sourcePanel=fingerprint(OLD/"panel.csv"),signals=fingerprint(OUT/"signals.csv"),ledger=fingerprint(OUT/"ledger.csv")))
    print(a.status.value_counts().to_string(),len(a),sub.t.nunique(),sub.signal.nunique())
if __name__=="__main__":main()
