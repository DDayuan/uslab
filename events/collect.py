"""Freeze SEC filing indexes and check archived GICS at the issuer level."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import csv,io,json
import pandas as pd
from discovery.collect import BASE, LIST, readfile, fetch
from discovery.panel import DAY, OUT as OLD
from discovery.agent import fingerprint
from audit import require
from feeds import save
ROOT=BASE/DAY
CACHE=ROOT/"submissions"
OUT=Path(__file__).resolve().parent/"output"/DAY

def universe():
    raw=readfile(ROOT,"members",[LIST])
    groups={r["Symbol"].replace(".","-"):r for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))}
    d=pd.read_csv(OLD/"coverage.csv")
    d=d[d.ok].copy()
    for r in d.itertuples():
        require(int(groups[r.t]["CIK"])==r.cik and groups[r.t]["GICS Sector"]==r.sector,"issuer mismatch "+r.t)
    d["industry"]=[groups[t]["GICS Sub-Industry"] for t in d.t]
    return d[["t","cik","sector","industry","first","added"]]

def filing_url(cik):
    return f"https://data.sec.gov/submissions/CIK{cik:010d}.json"

def main():
    CACHE.mkdir(parents=True,exist_ok=True)
    rows=universe()
    def get(row):
        try:
            raw=fetch(CACHE,row.t,[filing_url(row.cik)])
            require(int(json.loads(raw)["cik"])==row.cik,"CIK mismatch")
        except Exception as exc:return row.t,str(exc)[:160]
    errors={}
    with ThreadPoolExecutor(4) as pool:
        for i,res in enumerate(pool.map(get,rows.itertuples())):
            if res:errors[res[0]]=res[1]
            if (i+1)%50==0:print(i+1,len(errors),flush=True)
    save(CACHE/"failures.json",errors)
    print("Total",len(rows),"failed",len(errors))
if __name__=="__main__":main()
