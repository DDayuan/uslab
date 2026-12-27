from .collect import *
from feeds import read

def main():
    root=BASE/"2026-12-18"
    prior=CACHE/"risklab"/"20261219T120508111705"
    meta=read(prior/"manifest.json")
    def task(row):
        t=row["t"]
        if (root/(t+".y.meta")).exists():return
        name=t+".yahoo.json"
        links=urls(t,row["cik"],"y")
        if name in meta["files"]:
            v=meta["files"][name]
            raw=(prior/name).read_bytes()
            require(v["sha256"]==digest(raw) and v["url"] in links,"archive mismatch")
            (root/(t+".y.gz")).write_bytes(gzip.compress(raw,compresslevel=1,mtime=0))
            save(root/(t+".y.meta"),v)
        else:
            try:fetch(root,t+".y",links[2:]+links[:2])
            except ValueError:print("missing",t,flush=True)
    with ThreadPoolExecutor(5) as p:list(p.map(task,read(root/"pool.json")["companies"]))
if __name__=="__main__":main()
