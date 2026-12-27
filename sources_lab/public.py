"""Read only selected public data sources. Keep original bytes with per-file receipts."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent/"cache"/"public_history"
HF="https://huggingface.co/api/datasets/"
DATASETS={"speb":"speb/financial-data","xia":"Joshua-Xia/yahoo-finance-data"}
BROAD="https://www.broadinvestor.cn/briefing/NVDA-us-nvidia/2026-annual.html"
ALLOWED={"huggingface.co","www.broadinvestor.cn","www.gngresearch.com","ir.tesla.com","www.sec.gov"}
def stamp():
    return datetime.now(timezone.utc).isoformat()

def audit_file(path):
    info=json.loads(path.with_suffix(path.suffix+".receipt").read_text(encoding="utf8"))
    if sha256(path.read_bytes()).hexdigest()!=info["sha256"]:
        raise ValueError(f"local file mismatch: {path.name}")
    return info

def get(name,url,limit=10_000_000):
    path=ROOT/name
    if urlsplit(url).scheme!="https" or urlsplit(url).hostname not in ALLOWED or ROOT.resolve() not in path.resolve().parents:
        raise ValueError("Unexpected path or source")
    if path.exists():
        if audit_file(path)["url"]!=url:
            raise ValueError("Name already used for another source")
        return path
    with requests.get(url,stream=True,timeout=(10,45)) as r:
        r.raise_for_status()
        if urlsplit(r.url).scheme!="https":
            raise ValueError("Unexpected redirect")
        buf=bytearray()
        for part in r.iter_content(65536):
            buf.extend(part)
            if len(buf)>limit:
                raise ValueError("Response exceeds download limit")
        if not buf:
            raise ValueError("Empty file")
        info=dict(url=url,received=stamp(),httpDate=r.headers.get("Date"),size=len(buf),
                  sha256=sha256(buf).hexdigest())
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(buf)
    path.with_suffix(path.suffix+".receipt").write_text(json.dumps(info,indent=2),encoding="utf8")
    return path

def probe():
    for k,d in DATASETS.items():
        obj=json.loads(get(k+".json",HF+d).read_bytes())
        files=[r["rfilename"] for r in obj["siblings"]]
        print(d,obj.get("createdAt"),obj.get("lastModified"),obj.get("sha"),obj.get("cardData",{}).get("license"),len(files))
        print(files[:5],[n for n in files if "trend" in n.lower() or "estimate" in n.lower()][:8])
    print("BroadInvestor",get("broad-nvda.html",BROAD).stat().st_size)

if __name__=="__main__":
    probe()
