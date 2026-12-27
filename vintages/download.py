"""Pin two public tables, verify exact LFS byte lengths and SHA-256. Never import remote code."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json,hashlib,time
import requests
from sources_lab.public import HF, ROOT, get, stamp, audit_file
CACHE=ROOT/"candidateA"
REPOS={"eps":"siddharthmb/stocks-earnings-eps_estimate","sales":"siddharthmb/stocks-earnings-sales_estimate"}

def table(key):
    repo=REPOS[key]
    meta=json.loads(get("candidateA/"+key+".json",HF+repo).read_bytes())
    sha=meta["sha"]
    files=json.loads(get("candidateA/"+key+"-tree.json",HF+repo+"/tree/"+sha).read_bytes())
    name=key+"_estimate.csv"
    f,=[r for r in files if r["path"]==name]
    url="https://huggingface.co/datasets/"+repo+"/resolve/"+sha+"/"+name
    dst=CACHE/name
    tmp=dst.with_suffix(".partial")
    size=f["size"]
    if not dst.exists():
        for attempt in range(4):
            start=tmp.stat().st_size if tmp.exists() else 0
            if start==size:break
            try:
                with requests.get(url,headers={"Range":f"bytes={start}-"} if start else {},stream=True,timeout=(15,75)) as r:
                    r.raise_for_status()
                    if start and (r.status_code!=206 or not r.headers.get("Content-Range","").startswith("bytes "+str(start)+"-")):raise ValueError("resume")
                    if not start and r.status_code!=200:raise ValueError("partial reply")
                    before=start
                    with tmp.open("ab") as w:
                        for part in r.iter_content(1024**2):
                            start+=len(part)
                            if start>size:raise ValueError("length")
                            w.write(part)
                            if start//(1024**2)%100==0:print(key,start//(1024**2),flush=True)
                    if before==start:raise ValueError("no bytes")
                    http=r.headers.get("Date")
            except requests.RequestException as exc:
                print(key,type(exc).__name__,flush=True)
                time.sleep(2)
        with tmp.open('rb') as fh:sha256=hashlib.file_digest(fh,"sha256").hexdigest()
        if sha256!=f['lfs']['oid'] or tmp.stat().st_size!=size:raise ValueError(key+" LFS mismatch")
        tmp.replace(dst)
        dst.with_suffix(".csv.receipt").write_text(json.dumps(dict(url=url,received=stamp(),httpDate=locals().get("http"),size=size,sha256=sha256),indent=2),encoding="utf8")
    receipt=json.loads(dst.with_suffix(".csv.receipt").read_bytes())
    with dst.open("rb") as fh:actual=hashlib.file_digest(fh,"sha256").hexdigest()
    if receipt["url"]!=url or dst.stat().st_size!=size or actual!=f["lfs"]["oid"] or receipt["sha256"]!=actual:raise ValueError("unverified history")
    print(key,size,actual[:12],flush=True)
    return dst

if __name__=="__main__":
    with ThreadPoolExecutor(2) as pool:list(pool.map(table,REPOS))
