"""Export the current empty-account scenario and evidence links. No trading interface."""
from pathlib import Path
import csv
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tech.server import state
from tech.plan import size
from feeds import ROOT

def export():
    status=state()
    if not status["valid"]:raise ValueError(status.get("error","正在更新"))
    r=status["report"]
    normal=size(r,{"mode":"stress"})
    strict=size(r,{"mode":"reserve"})
    target=ROOT/("月底组合与估值-"+r["date"]+".csv")
    with target.open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f)
        w.writerow(["美东日期","代码","公司","行业","美元收盘","原策略权重%","严格目标USD","严格首批预演USD","压力目标USD","压力首批预演USD","压力首批整股","压力全期整股","营业收入同比%","营业利润率%","滚动市盈率约","半年收益%","近63日年化波动%","偏离200日线%","基础仓","趋势仓","未进趋势仓原因","财报期末","报告","披露日","SEC链接","数据批次","偏好占股票预算%","PS","PB","50/30/20评分","PE得分","PS得分","PB得分","现金流/市值%","股数日期","股数","归属权益USD","滚动收入USD","滚动营业利润USD","滚动经营现金流USD","滚动资本开支USD","月末复核","最早观察日","当前可新增USD"])
        for t in sorted(normal["lines"],key=lambda t:-normal["lines"][t]["target"]):
            a=r["assets"][t]
            sec=a["sec"] or {}
            p,q=normal["lines"][t],strict["lines"][t]
            pct=lambda k:round(a[k]*100,4) if a[k] is not None else ""
            m=a["multiples"]
            score=a["points"] or {}
            w.writerow([r["date"],t,a["name"],a["group"],a["close"],pct("weight"),q["target"],q["buy"],p["target"],p["buy"],p["whole"],p["fullWhole"],pct("growth"),pct("margin"),round(a["val"]["pe"],2) if a["val"] else "",pct("half"),pct("vol"),pct("trend"),"是" if a["basic"] else "否","是" if a["tilt"] else "否","、".join(a["reasons"]),sec.get("end"),sec.get("form"),sec.get("filed"),sec.get("url"),r["id"],
                        pct("focus"),*[round(m[k],3) if k in m else "" for k in ("ps","pb")],
                        *[round(score[k],3) if k in score else "" for k in ("mix","pe","ps","pb")],
                        round(100*m["fcfYield"],4) if "fcfYield" in m else "",
                        *[sec.get(k) for k in ("sharesDate","shares","book","ttmSales","ttmOp","ttmCfo","ttmCapex")],
                        strict["schedule"][0]["review"],strict["schedule"][0]["trade"],strict["availableNow"]])
    print(target)
if __name__=="__main__":export()
