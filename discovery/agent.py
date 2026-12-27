"""Offline RD-Agent tasks. No model calls, generated Python or broker credentials."""
from pathlib import Path
from hashlib import sha256
from itertools import product
import json
import sys
import pandas as pd

OUT = Path(__file__).resolve().parent / "output" / "2026-12-18"
KEY = ["signal", "t"]
INPUT = KEY + ["adj", "group", "capital", "value", "earningsYield", "growth", "cashChange"]
GRID = list(product(("r1", "r2"), ("value", "earningsYield"), ("growth", "cashChange")))

def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()

def prepare(data):
    x = data[INPUT].copy()
    px = x.pivot(index="signal", columns="t", values="adj").sort_index()
    for h in (1,2):
        s = (1 - px / px.shift(h)).reindex(columns=px.columns)
        x["r"+str(h)] = s.to_numpy()[px.index.get_indexer(x.signal), px.columns.get_indexer(x.t)]
    return x

def score(data, spec):
    cols = [spec["weak"], spec["yield"], spec["improve"]]
    if tuple(cols) not in GRID or set(spec) != {"weak","yield","improve"}:
        raise ValueError("outside registered grid")
    g = data[data.capital > 0].dropna(subset=cols+["group"]).groupby(["signal","group"])
    ranks = g[cols].rank(method="average",pct=True)
    return ranks.prod(axis=1).where(g.t.transform("size")>1).reindex(data.index)

def experiment():
    from rdagent.components.coder.factor_coder.factor import FactorTask, FactorExperiment
    return FactorExperiment(sub_tasks=[
        FactorTask("f%02d"%i, "Within-sector weakness with yield and improvement",
                   " * ".join("sector_percentile("+k+")" for k in triple),
                   variables=dict(zip(("weak","yield","improve"),triple)))
        for i,triple in enumerate(GRID,1)])

def main():
    from importlib.metadata import version
    exp = experiment()
    panel = OUT/"panel.csv"
    if fingerprint(panel) != json.loads((OUT/"sources.json").read_bytes())["panel"]:
        raise ValueError("panel checksum")
    tasks = {t.factor_name:{"spec":t.variables,"task":t.get_task_information()} for t in exp.sub_tasks}
    if sys.argv[1:]==["--feedback"]:
        from .research import choose
        manifest=json.loads((OUT/"tasks.json").read_bytes())
        if tasks != manifest["tasks"] or manifest["panel"] != fingerprint(panel):
            raise ValueError("different task batch")
        results=pd.read_csv(OUT/"train.csv")
        best=choose(results,tasks)
        exp.result=results.set_index("key")
        lock=dict(selected=best, train=fingerprint(OUT/"train.csv"), tasks=fingerprint(OUT/"tasks.json"),
                  result=json.loads(exp.result.to_json(orient="index",double_precision=15)))
        path=OUT/"experiment.json"
        if path.exists() and lock!=json.loads(path.read_bytes()):
            raise ValueError("locked experiment changed, create a new batch")
        if not path.exists():path.write_text(json.dumps(lock,indent=2),encoding="utf-8")
        print("Frozen",best,tasks[best]["spec"])
        return
    data=prepare(pd.read_csv(panel,usecols=INPUT))
    features=data[KEY+["r1","r2"]].copy()
    for task in exp.sub_tasks:
        features[task.factor_name]=score(data,task.variables)
    dest=OUT/"features.csv"
    raw=features.to_csv(index=False,lineterminator="\n").encode()
    meta=dict(version=version("rdagent"),tasks=tasks,panel=fingerprint(panel),features=sha256(raw).hexdigest())
    if (OUT/"experiment.json").exists() and meta!=json.loads((OUT/"tasks.json").read_bytes()):
        raise ValueError("do not overwrite a frozen batch")
    dest.write_bytes(raw)
    (OUT/"tasks.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    print(meta["version"],len(tasks),len(features))

if __name__=="__main__":main()
