"""Optional download of public analyst snapshots for historical research."""
from .public import DATASETS, HF, get, ROOT
from tech.market import UNIVERSE
from time import sleep
import argparse
import requests

FILES={"speb":["raw/stock_eps_trends.parquet","raw/stock_earnings_estimates.parquet",
               "raw/stock_earnings_history.parquet"],
       "xia":["data/stock_earning_estimates.parquet","data/stock_revenue_estimates.parquet"]}
PINS={"speb":"613d9c1aebae601422aaa6a833cd1c3e7b304131",
      "xia":"43355b8ce168430cfe3b81f3057fa3a3c356e773"}

RELEASES=["fourth-quarter-2025","first-quarter-2026","second-quarter-2026","third-quarter-2026"]
SEC="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm"

def disclosures():
    for term in RELEASES:
        url="https://ir.tesla.com/press-release/earnings-consensus-"+term
        try:
            f=get("tesla/"+term+".html",url)
            print(f.name,f.stat().st_size,flush=True)
        except requests.RequestException as exc:
            code=getattr(getattr(exc,"response",None),"status_code",None)
            print(term,type(exc).__name__,code,flush=True)
            if code in (401,403,429) or code is None:
                break
        sleep(1.5)
    try:
        print(get("nvda-20260125.htm",SEC).stat().st_size)
    except requests.RequestException as exc:
        print("SEC",type(exc).__name__,getattr(getattr(exc,"response",None),"status_code",None))

def fetch_hf():
    for key,repo in DATASETS.items():
        pin=PINS[key]
        jobs=[(key+"-tree.json",HF+repo+"/tree/"+pin+"/"+FILES[key][0].split('/')[0]),
              (key+"-commits.json",HF+repo+"/commits/main")]
        jobs.extend((key+"/"+name.split('/')[-1],f"https://huggingface.co/datasets/{repo}/resolve/{pin}/{name}") for name in FILES[key])
        for name,url in jobs:
            try:
                path=get(name,url,25_000_000)
                print(name,path.stat().st_size,flush=True)
            except (requests.RequestException,ValueError) as e:
                print(name,type(e).__name__,getattr(getattr(e,"response",None),"status_code",None),flush=True)

def fetch_public():
    for t in sorted(UNIVERSE):
        name="gng-20261217/"+t+".html"
        if not (ROOT/name).exists():
            sleep(1.5)
        try:
            path=get(name,f"https://www.gngresearch.com/stock/{t}/forecast/")
            print(t,path.stat().st_size,flush=True)
        except requests.RequestException as e:
            code=getattr(getattr(e,"response",None),"status_code",None)
            print(t,type(e).__name__,code,flush=True)
            if code in (401,403,429) or code is None:
                raise SystemExit("Stopped fetching public estimates")

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("group",choices=("hf","public","disclosures"))
    {"hf":fetch_hf,"public":fetch_public,"disclosures":disclosures}[cli.parse_args().group]()
