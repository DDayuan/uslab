"""Build an independent local report from authenticated raw forecast snapshots."""
import argparse
import csv
import io
import os
import uuid

from feeds import CACHE, digest
from forward import consensus
from tech.market import UNIVERSE
from .ledger import HERE, METRICS, canonical, collect_history, compare, daily, summarize


def produce(captures,issues):
    days = daily(captures)
    windows=[]
    for left,right in zip(days,days[1:]):
        rows=compare(left,right)
        windows.append(dict(previous=left["day"],day=right["day"],rows=rows,summary=summarize(rows)))
    return dict(version="R4",days=days,windows=windows,issues=issues,
                names={t:v[0] for t,v in UNIVERSE.items()})


def csv_bytes(data):
    f=io.StringIO(newline="")
    w=csv.writer(f,lineterminator="\n")
    w.writerow(["前次观察日_纽约","本次观察日_纽约","代码","财年","期末","指标","单位","上次","本次",
                "绝对变化","相对变化_小数","状态","前页面更新日","本页面更新日","上次表内覆盖","本次表内覆盖","同源核对","链接"])
    for win in data["windows"]:
        for r in win["rows"]:
            for k in METRICS:
                v=r[k]
                w.writerow([r["previousDay"],r["day"],r["t"],r["year"],r["end"],k,
                            "十亿美元" if k=="sales" else "美元/股",v["old"],v["new"],v["delta"],
                            v["fraction"],v["status"],r["oldUpdated"],r["updated"],r["oldCoverage"],
                            r["coverage"],r["reviewed"],r["url"]])
    return f.getvalue().encode("utf-8-sig")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect",action="store_true",help="先另存公开原始页面，再核验历史")
    args=p.parse_args()
    added=consensus.collect() if args.collect else None
    root=CACHE/"consensus"
    archive=HERE/"archive"
    captures,issues=collect_history(root,archive)
    data=produce(captures,issues)
    body=canonical(data).replace(b"<",b"\\u003c")
    html=(HERE/"template.html").read_bytes().replace(b"__CONTENT__",body)
    out=HERE/"output"
    out.mkdir(exist_ok=True)
    artifacts={"history.json":body,"index.html":html,"changes.csv":csv_bytes(data)}
    files=[*sorted(HERE.glob("*.py")),HERE/"template.html",HERE/"README.md",
           *sorted((HERE/"checks").glob("*.json")), *sorted(archive.glob("*.json")),
           HERE.parent/"forward"/"consensus.py",HERE.parent/"tech"/"market.py",HERE.parent/"feeds.py"]
    manifest=dict(version="R4",files={f.relative_to(HERE.parent).as_posix():digest(f.read_bytes()) for f in files},
                  inputs={a["id"]:a["manifest"] for a in captures},
                  outputs={k:digest(v) for k,v in artifacts.items()})
    artifacts["manifest.json"]=canonical(manifest)
    for key,raw in artifacts.items():
        tmp=out/(uuid.uuid4().hex+".tmp")
        tmp.write_bytes(raw)
        os.replace(tmp,out/key)
    print("R4",len(captures),"份快照",len(data["days"]),"个纽约观察日")
    if data["windows"]:
        print(data["windows"][-1]["summary"])
    for issue in issues:
        print("未纳入",issue["batch"],issue["reason"])
    newest=max([c["id"] for c in captures]+[e["batch"] for e in issues])
    if newest not in manifest["inputs"] or (added and added.name not in manifest["inputs"]):
        raise SystemExit("新批次校验未通过，页面只显示已核验的历史记录")


if __name__=="__main__":
    main()
