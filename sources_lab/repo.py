"""Inspect public HF version metadata and follow the published commits pagination."""
import json
from .public import HF, ROOT, get
import requests
from time import sleep

UPSTREAM="defeatbeta/yahoo-finance-data"
PREFIX=HF+UPSTREAM
PAGES=ROOT/"versions"

def versions():
    files=sorted(PAGES.glob("page*.json"))
    return [row for p in files for row in json.loads(p.read_bytes())]

def inspect():
    obj=json.loads(get('upstream.json',PREFIX).read_bytes())
    print(obj.get("createdAt"),obj.get("lastModified"),obj.get("cardData",{}).get("license"),
          [s["rfilename"] for s in obj["siblings"] if "estimate" in s["rfilename"]],flush=True)
    url=PREFIX+"/commits/main"
    for i in range(15):
        path=get(f"versions/page{i:02}.json",url)
        data=json.loads(path.read_bytes())
        if not data:
            break
        print(i,len(data),data[0]["date"],data[-1]["date"],data[0]["title"][:42],flush=True)
        if len(data)<50:
            break
        # Link header on the public Hugging Face API identifies the next page.
        with requests.get(url,timeout=30) as r:
            r.raise_for_status()
            if r.json()!=data:
                raise ValueError("version index advanced during collection")
            url=r.links.get("next",{}).get("url")
        if not url or not url.startswith(PREFIX+"/commits/"):
            break
        sleep(1)

if __name__=="__main__":
    inspect()
