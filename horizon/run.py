import argparse
from pathlib import Path
import json
import pandas as pd
from feeds import digest
from fundamentals.data import BASE
from .panel import build,ROOT
from .model import MODELS,walk,summary,rebalance,incremental
from .transfer import windows

HERE=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--batch")
    args=parser.parse_args()
    folder=ROOT/args.batch if args.batch else max(f.parent for f in ROOT.glob("*/manifest.json"))
    m,df,px=build(folder)
    out=HERE/"output"/folder.name
    out.mkdir(parents=True,exist_ok=True)
    rows=[[],[],[]]
    for clock,g in df.groupby("clock"):
        for h in (1,2,3):
            for bag,v in zip(rows,walk(g,h,MODELS,True),strict=True):
                bag.append(v.assign(clock=clock))
    monthly,pred,beta=[pd.concat(x,ignore_index=True) for x in rows]
    now=pred[(pred.signal==m["session"])&(pred.model!="legacy")].copy()
    settled=pred[pred.actual.notna()].copy()
    settled["absError"]=(settled.actual-settled.predicted).abs()
    settled["naiveError"]=(settled.actual-settled.reference).abs()
    settled["zeroError"]=settled.actual.abs()
    errors=settled.groupby(["clock","t","h","model"]).agg(n=("actual","size"),mae=("absError","mean"),
                    baseMae=("naiveError","mean"),flatMae=("zeroError","mean")).reset_index()
    now=now.merge(errors,how="left",on=["clock","t","h","model"])
    def save(key,v):v.to_csv(out/(key+".csv"),encoding="utf-8-sig",index=False)
    for key,v in {"panel":df,"forecasts":pred,"coefficients":beta,"monthly":monthly,"current":now,
                  "validation":summary(monthly),"rebalanced":rebalance(pred,px)}.items():save(key,v)
    print(out,flush=True)
    prior=HERE.parent/"fundamentals"/"output"
    a=prior/"manifest.json"
    if json.loads(a.read_text("utf8"))["archive"]["id"]==m["id"]:
        save("original_windows",windows(prior))
    save("increment",incremental(df))
    files=[*HERE.glob("*.py"),HERE/"PLAN.md",*[HERE.parent/p for p in ["fundamentals/data.py","fundamentals/collect.py",
           "fundamentals/replay.py","cashroa/replay.py","cashroa/filings.py","factorlab/data.py","tech/facts.py",
           "audit.py","forward/actuals.py","feeds.py","sessions.py","tech/market.py"]]]
    manifest=dict(batch=folder.name,close=m["session"],archiveSHA=digest(a.read_bytes()),source=digest((folder/"manifest.json").read_bytes()),
                  prior=BASE.name,priorSHA=digest((BASE/"manifest.json").read_bytes()),models=MODELS,
                  code={str(p.relative_to(HERE.parent)):digest(p.read_bytes()) for p in files},
                  outputs={p.name:digest(p.read_bytes()) for p in out.glob("*.csv")})
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf8")
    print("done")

if __name__=="__main__":main()
