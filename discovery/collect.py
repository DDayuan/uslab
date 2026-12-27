"""Archive public source bytes with independent per-file receipts. No broker API."""
import csv,gzip,io,json,os,re,threading,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
from feeds import CACHE,now,digest,save,YAHOO
from sessions import completed
from audit import require
from tech.market import UNIVERSE

BASE=CACHE/"discovery"
LIST="https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
CIKS="https://www.sec.gov/files/company_tickers.json"
lock=threading.Lock()
last=0.
def throttle():
    global last
    with lock:
        time.sleep(max(0,.35-(time.monotonic()-last)))
        last=time.monotonic()

def urls(t,cik,k):
    if k=="sec":return [f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"]
    if k=="sa":return [f"https://api.stockanalysis.com/api/symbol/s/{t}/history?range=5Y"]
    return [host+t+"?interval=1d&range="+years+"&events=div%2Csplits" for years in ("10y","5y") for host in (YAHOO,YAHOO.replace("query1","query2"))]

def readfile(path,key,allowed):
    m=json.loads((path/(key+".meta")).read_bytes())
    raw=gzip.decompress((path/(key+".gz")).read_bytes())
    require(m["url"] in allowed and m["sha256"]==digest(raw),"invalid receipt "+key)
    return raw

def fetch(path,key,links):
    if (path/(key+".meta")).exists():return readfile(path,key,links)
    for url in links:
        try:
            sec="sec.gov/" in url
            if sec:throttle()
            agent=os.getenv("SEC_USER_AGENT","USLab/1.0 personal financial research (Python requests)") if sec else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 USLab/1.0"
            r=requests.get(url,headers={"User-Agent":agent},timeout=(6,25))
            if r.status_code==429:time.sleep(30)
            r.raise_for_status()
            raw=r.content
            if key!="members":
                obj=json.loads(raw)
                if key.endswith(".y"):require(obj["chart"]["result"][0]["timestamp"],"no chart")
                if key.endswith(".sa"):require(obj["data"],"no bars")
                if key.endswith(".sec"):require("facts" in obj,"no facts")
            (path/(key+".gz")).write_bytes(gzip.compress(raw,compresslevel=1,mtime=0))
            save(path/(key+".meta"),dict(url=url,sha256=digest(raw),received=now().isoformat(),httpDate=r.headers.get("Date")))
            return raw
        except Exception as e:err=str(e)[:180]
    raise ValueError(err)

def inventory(path):
    listing=csv.DictReader(io.StringIO(fetch(path,"members",[LIST]).decode("utf-8-sig")))
    registry={r["ticker"]:int(r["cik_str"]) for r in json.loads(fetch(path,"ciks",[CIKS])).values()}
    pool={}
    omitted={}
    for row in sorted(listing,key=lambda r:(r["Symbol"] not in UNIVERSE,r["Symbol"])):
        t=row["Symbol"].replace(".","-")
        cik=int(row["CIK"])
        if not re.fullmatch("[A-Z-]+",t) or registry.get(t)!=cik:omitted[t]="CIK mismatch";continue
        if cik in pool:omitted[t]="duplicate class";continue
        pool[cik]=dict(t=t,cik=cik,sector=row["GICS Sector"],name=row["Security"],added=row["Date added"])
    save(path/"pool.json",dict(companies=list(pool.values()),excluded=omitted))
    return list(pool.values())

def main():
    path=BASE/completed()
    path.mkdir(parents=True,exist_ok=True)
    rows=inventory(path)
    print(path,len(rows),flush=True)
    def grab(a):
        t,k=a
        key=t["t"]+"."+k
        try:fetch(path,key,urls(t["t"],t["cik"],k))
        except Exception as exc:return key,str(exc)[:190]
    errors={}
    with ThreadPoolExecutor(9) as pool:
        for i,res in enumerate(pool.map(grab,[(r,k) for r in rows for k in ("y","sa","sec")]),1):
            if res:errors[res[0]]=res[1]
            if i%60==0:print(i,len(errors),flush=True)
    save(path/"failures.json",errors)
    print("done",len(errors),flush=True)
if __name__=="__main__":main()
