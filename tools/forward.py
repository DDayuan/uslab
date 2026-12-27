"""Separate real-time captured, pre-execution forecasts from retrospective refits."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from feeds import CACHE,read,save,verify,digest
from research import STOCKS, VERSION
from sessions import calendar
from audit import audit
from app import state


def captured(folder, manifest, report):
    day=manifest["session"]
    if report["date"]!=day or report["model"]["signal"]!=day or report["model"]["preview"]:
        return False
    cal=calendar()
    d=pd.Timestamp(day)
    next_day=cal.next_session(d)
    # Be conservative: all required raw files and the actual prediction must exist before the next open.
    stored=pd.Timestamp((folder/"research.json").stat().st_mtime,unit="s",tz="UTC")
    return (d.month!=next_day.month and cal.session_close(d)<=pd.Timestamp(manifest["started"])
            <=pd.Timestamp(manifest["finished"])<=stored<cal.session_open(next_day))


def score(adj, report):
    day=pd.Timestamp(report["date"])
    start=calendar().next_session(day)
    target=calendar().date_to_session(day.replace(day=1)+pd.DateOffset(months=4),direction="next")
    row={"session":str(day.date()),"entry":str(start.date()),"exit":str(target.date()),
         "run":report["id"], "engine":report["engine"], "version":report["version"]}
    if day<adj.index[0]:
        return dict(row,status="outside_window")
    if target>adj.index[-1]:
        return dict(row,status="pending")
    gross=adj.loc[target]/adj.loc[start]
    truth=(gross[STOCKS]-gross["SPY"]).to_numpy()
    pred=np.array([report["model"]["prediction"][t] for t in STOCKS])
    return dict(row,status="settled", mse=float(((truth-pred)**2).mean()),
                zero_mse=float((truth**2).mean()),actual=dict(zip(STOCKS,truth.tolist())))


def ledger():
    current=state()
    if not current["valid"]:
        raise ValueError("当前快照未通过核验，暂停计算已实现结果")
    latest=current["report"]
    adj=audit(CACHE/latest["id"])[0]
    results={}
    for folder in sorted(CACHE.glob("20*")):
        if not (folder/"research.json").exists():
            continue
        report=read(folder/"research.json")
        if report["version"]!=VERSION or report["model"]["preview"]:
            continue
        m=verify(folder)
        if report["id"]!=folder.name or not captured(folder,m,report):
            continue
        key=report["date"]
        if key in results:
            continue
        log=read(folder/"models.json")
        if log[-1]!=report["model"]:
            raise ValueError("研究结果与归档模型不一致 "+folder.name)
        results[key]=dict(score(adj,report),sha256=digest((folder/"research.json").read_bytes()))
    settled=[s for s in results.values() if s["status"]=="settled"]
    out={"asof":latest["date"],"valuationRun":latest["id"],"captured":len(results),
         "settled":len(settled),"forecasts":list(results.values())}
    if settled:
        for k in ("mse","zero_mse"):
            out["r"+k]=float(np.sqrt(np.mean([s[k] for s in settled])))
    save(CACHE/"forward.json",out)
    print("真实留档月末",len(results),"已兑现",len(settled),"详见 cache/forward.json")
    if not settled:
        print("尚无可评价的前瞻样本，历史重算不计入。")


if __name__=="__main__":
    ledger()
