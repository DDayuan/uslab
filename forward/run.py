"""Generate a research-only HTML, JSON and CSV from an audited closing batch."""
import argparse
import csv
import io
import json
import os
import uuid
from feeds import ROOT,read,save,digest,now
from sessions import calendar,next_session
from tech.market import UNIVERSE,CACHE
from tech.server import state
from forward import consensus
from forward.actuals import actuals
from forward.model import forecast,verify_row,VERSION,USER_GOAL

HERE=ROOT/"forward"
OUTPUT=HERE/"output"

def code_digest():
    files=sorted(HERE.glob("*.py"))+sorted((HERE/"inputs").glob("*.json"))+[HERE/"template.html"]
    return digest(b"".join(p.read_bytes().replace(b"\r\n",b"\n") for p in files))

def produce(snapshot,folder):
    if not snapshot.get("valid"):raise ValueError("行情过期或尚未核验")
    r=snapshot["report"]
    market=CACHE/r["id"]
    day=r["date"]
    c=consensus.load(folder,day)
    rows=[]
    for t in sorted(UNIVERSE):
        f=actuals(market,t,day)
        a=r["assets"][t]
        x=forecast(t,a,c[t],f,day)
        x["sources"]={name:snapshot["sources"]["files"][t+"."+name+".json"]
                      for name in ("yahoo","nasdaq","check","sec") if t+"."+name+".json" in snapshot["sources"]["files"]}
        rows.append(x)
    return dict(version=VERSION,day=day,asOf=now().isoformat(),id=r["id"],consensus=folder.name,
                expires=calendar().session_close(next_session(day)).isoformat(),
                goal=USER_GOAL,digest=code_digest(),rows=rows)

def validate(payload):
    if (payload["version"]!=VERSION or payload["digest"]!=code_digest() or payload["goal"]!=USER_GOAL
        or set(payload)!={"version","day","asOf","id","consensus","expires","goal","digest","rows"}
        or [r["t"] for r in payload["rows"]]!=sorted(UNIVERSE)):
        raise ValueError("非 F2 证据报告、代码或标的集合不匹配")
    estimates=CACHE.parent/"consensus"/payload["consensus"]
    c=consensus.load(estimates,payload["day"])
    for r in payload["rows"]:
        verify_row(r,c[r["t"]],payload["day"])

def report_csv(payload):
    b=io.StringIO(newline="")
    w=csv.writer(b)
    w.writerow(["版本","收盘日","代码","公司","收盘USD","预测财年","营收十亿美元","营业利润十亿美元","净利润十亿美元",
                "自由现金流十亿美元","每股收益USD","EPS口径","次年营收增长率%","数据状态","机构预期更新日","机构来源",
                "管理层指引期间","指引摘要","指引来源","符合期间检查的全年营收区间下界","上界","指引区间口径",
                "分析师一年目标价最低USD","平均USD","中位USD","最高USD","决策状态","SEC申报"])
    for r in payload["rows"]:
        c,g=r["cons"],r["guide"]
        target=c["targets"] or {}
        for i,p in enumerate(r["years"]):
            missing=[k for k in ("sales","op","net","fcf","eps") if p[k] is None]
            w.writerow([payload["version"],payload["day"],r["t"],r["name"],r["quote"],p["fy"],
                        p["sales"],p["op"],p["net"],p["fcf"],p["eps"],
                        ("非 GAAP" if c["adjusted"] else "待核对") if p["eps"] is not None else None,
                        100*r["nextGrowth"] if i==1 and r["nextGrowth"] is not None else None,
                        "未取得 "+" / ".join(missing) if missing else "机构汇总",c["date"],c["url"],
                        g["period"],g["guide"],g["url"],*((r["span"] or [None,None]) if i==0 else [None,None]),
                        (r["bridge"] or r["guidanceCheck"]) if i==0 else None,
                        *[target.get(k) if not i else None for k in ("low","average","median","high")],
                        "证据不足，不生成估值或交易决策",r["actual"]["url"]])
    return b.getvalue()
def publish(payload):
    validate(payload)
    OUTPUT.mkdir(parents=True,exist_ok=True)
    body=json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
    page=(HERE/"template.html").read_text(encoding="utf-8").replace("__REPORT_JSON__",body)
    if len(payload["rows"])!=len(UNIVERSE) or payload["day"] not in page:raise ValueError("未完整呈现")
    items={"forecast.csv":report_csv(payload).encode("utf-8-sig"),"report.json":body.encode(),"index.html":page.encode()}
    for name,data in items.items():
        temp=OUTPUT/(uuid.uuid4().hex+".tmp")
        temp.write_bytes(data)
        os.replace(temp,OUTPUT/name)
    save(OUTPUT/"ready.json",dict(version=VERSION,code=payload["digest"],id=payload["id"],sha256=digest(items["index.html"]),report=digest(items["report.json"])))
    print(payload["day"],VERSION,len(payload["rows"]),"家公司，原始预期核对通过，不生成交易决策")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--consensus",help="显式复用本机某个已核验批次")
    args=p.parse_args()
    s=state()
    if not s["valid"]:raise ValueError(s.get("error","行情核验中"))
    if args.consensus:
        parent=CACHE.parent/"consensus"
        folder=(parent/args.consensus).resolve()
        if folder.parent!=parent.resolve():raise ValueError("批次名不合法")
    else:folder=consensus.collect()
    payload=produce(s,folder)
    latest=state()
    if not latest["valid"] or latest["report"]["id"]!=payload["id"]:raise ValueError("行情已更新，重新运行")
    publish(payload)
if __name__=="__main__":main()
