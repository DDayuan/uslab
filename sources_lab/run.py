"""Generate a local, read-only cross-source audit. No market or portfolio output."""
from collections import Counter
from decimal import Decimal
import csv
import io
import json

from audit import require
from feeds import digest, read
from .verify import company_sources, gng, parquet, check
from .public import HERE
from .repo import PREFIX


def report():
    log={}
    companies=company_sources(log)
    trends=gng(log)
    db=parquet(log)
    info=read(check("upstream.json",PREFIX,log))
    versions=read(check("versions/page00.json",PREFIX+"/commits/main",log))
    require(versions[0]["id"]==info["sha"],"上游版本不一致")
    byday=Counter(r["sourceDay"] for r in db["speb"] if r["period"]=="+1y")
    audit=dict(annual=len(db["speb"]),same=Counter(r["comparison"] for r in db["speb"]),
               sourceDays=len(byday),completeDays=[d for d in sorted(byday) if byday[d]==25],
               earliest=min(byday),through=max(byday),versionsOnFirstPage=len(versions),
               upstreamFiles=[r["rfilename"] for r in info["siblings"] if "estimate" in r["rfilename"]])
    return dict(version="R5",**companies,**db,trends=trends,audit=audit),log


def table(records):
    s=io.StringIO(newline="")
    writer=csv.DictWriter(s,fieldnames=records[0].keys(),lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return s.getvalue().encode("utf-8-sig")


def as_number(v):
    if isinstance(v,Decimal):
        return float(v)
    raise TypeError(type(v))


def main():
    data,log=report()
    payload=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":"),default=as_number)
    output=HERE/"output"
    output.mkdir(exist_ok=True)
    files={k+".csv":table(data[k]) for k in ["trends","speb","xia","comparison","stats"]}
    files["tesla.csv"]=table([dict(published=r["published"],fy=r["fy"],field=k,**v,source=r["source"])
                             for r in data["evidence"]["tesla"] for k,v in r["fields"].items()])
    files["audit.json"]=payload.encode()
    files["index.html"]=(HERE/"template.html").read_text(encoding="utf-8").replace(
        "__REPORT__",payload.replace("<",r"\u003c")).encode()
    source=[*sorted(HERE.glob("*.py")),HERE/"evidence.json",HERE/"template.html",HERE/"README.md",
            HERE.parent/"forward"/"consensus.py",HERE.parent/"tech"/"market.py",HERE.parent/"feeds.py"]
    receipt=dict(version="R5",inputs=log,duckdb=data["reader"],
                 files={p.relative_to(HERE.parent).as_posix():digest(p.read_bytes()) for p in source},
                 outputs={k:digest(v) for k,v in files.items()})
    files["manifest.json"]=json.dumps(receipt,ensure_ascii=False,indent=2).encode()
    for k,b in files.items():
        (output/k).write_bytes(b)
    print(data["audit"],"GNG",len(data["trends"]),"Tesla IR",len(data["evidence"]["tesla"]))

if __name__=="__main__":
    main()
