"""Small, deterministic data contract shared between the two environments."""
import json
import numpy as np
import pandas as pd
from .agent import OUT,KEY,fingerprint

CUT="2024-12-31"

def choose(train,tasks):
    if (set(train.key)!=set(tasks) or train.key.duplicated().any() or
        not ((train["last"]<=CUT)&(train.h==1)&(train.stage=="neutral")&
             (train.metric=="rankIC")&np.isfinite(train["mean"])).all()):
        raise ValueError("invalid exploration metrics")
    return train.sort_values(["mean","key"],ascending=[False,True]).iloc[0].key

def data(locked=False):
    meta=json.loads((OUT/"tasks.json").read_bytes())
    for k in ("panel","features"):
        if fingerprint(OUT/(k+".csv"))!=meta[k]:raise ValueError("checksum "+k)
    selected=None
    if locked:
        lock=json.loads((OUT/"experiment.json").read_bytes())
        for k,f in [("train","train.csv"),("tasks","tasks.json")]:
            if lock[k]!=fingerprint(OUT/f):raise ValueError("frozen file changed "+f)
        selected=choose(pd.read_csv(OUT/"train.csv"),meta["tasks"])
        if selected!=lock["selected"]:raise ValueError("selection mismatch")
    d=pd.read_csv(OUT/"panel.csv").merge(pd.read_csv(OUT/"features.csv"),on=KEY,validate="one_to_one",how="outer",indicator=True)
    if not d._merge.eq("both").all():raise ValueError("keys mismatch")
    return d,meta["tasks"],selected

def evaluate(d,names):
    from validation.run import panel,summary
    live=d.dropna(subset=["trade"]).copy()
    if not live.groupby("signal").trade.nunique().eq(1).all():raise ValueError("trade date mismatch")
    px=live.pivot(index="signal",columns="t",values="adj")
    op=live.pivot(index="trade",columns="t",values="entry")
    for x in (px,op):x.index=pd.to_datetime(x.index)
    ic,obs=panel(px,live,op,names)
    ic=ic[ic.h.isin([1,2])]
    if not np.isfinite(ic[["ic","rankIC"]]).all().all():raise ValueError("unsettled forward returns")
    return ic,obs,summary(ic,names)

def train():
    d,tasks,_=data()
    names={k:k for k in tasks}
    ic,obs,s=evaluate(d[d.trade<=CUT],names)
    if not (ic.exit<=CUT).all():raise ValueError("leaking test data")
    tab=s[(s.stage=="neutral")&(s.h==1)&(s.metric=="rankIC")].sort_values("key")
    choose(tab,tasks)
    path=OUT/"train.csv"
    raw=tab.to_csv(index=False,lineterminator="\n").encode()
    if (OUT/"experiment.json").exists() and path.read_bytes()!=raw:raise ValueError("locked")
    path.write_bytes(raw)
    ic.to_csv(OUT/"train_monthly.csv",index=False)
    obs.pivot(index=["signal","t"],columns="key",values="z").groupby(level=0).corr(method="spearman").groupby(level=-1).mean().to_csv(OUT/"similarity.csv")
    print(tab[["key","mean","hacT","avgNames","n"]].to_string(index=False))

if __name__=="__main__":train()
