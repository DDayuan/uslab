"""One-time paired F1 vs F2 audit only. Never imported in production."""
from pathlib import Path
from hashlib import sha256
import json,csv
folder=Path(__file__).resolve().parent

def audit():
    old=(folder/"withdrawn-F1-20261215.json").read_bytes()
    assert sha256(old).hexdigest()=="2e94f946493112fc634022e4485387ef43b0735239b07ee500b2ccd8234d2b51"
    old=json.loads(old)
    new=json.loads((folder/"verified-F2-20261215.json").read_bytes())
    assert old["id"]==new["id"] and old["consensus"]==new["consensus"]
    assert old["version"]=="F1" and new["version"]=="F2"
    before={r["t"]:r for r in old["rows"]}
    with (folder/"F1-to-F2-20261215.csv").open("w",encoding="utf-8-sig",newline="") as handle:
        w=csv.writer(handle)
        w.writerow(["美东收盘","代码","次财年","旧增速% 已撤回","触及旧行业上限","机构原始增速%","旧营收 已撤回 十亿美元","机构原始次年营收 十亿美元","营收差额 十亿美元","旧基准现值 已撤回","旧买入上限 已撤回","旧账户目标% 已撤回","F2决策","机构页面日期","机构来源","同批次网页SHA256"])
        for b in new["rows"]:
            a=before[b["t"]]
            assert a["cons"]["sha256"]==b["cons"]["sha256"] and a["quote"]==b["quote"]
            assert b["years"][1]["sales"]==a["cons"]["next"] and b["nextGrowth"]==a["implied"]
            assert all(v is None for v in b["decisions"].values())
            x=a["routes"][1]["path"][0]["sales"]
            y=b["years"][1]["sales"]
            w.writerow([new["day"],b["t"],b["cons"]["year"]+1,round(a["growth"]*100,4),
                        "是" if a["growth"]==a["ceiling"] else "否",round(100*b["nextGrowth"],4),
                        round(x,6),y,round(y-x,6),round(a["routes"][1]["pv"],2),round(a["entry"],2),
                        round(a["allocation"]*100,4),"未生成",b["cons"]["date"],b["cons"]["url"],b["cons"]["sha256"]])
    print("Paired",len(before),"symbols on",old["day"],old["id"],old["consensus"])

if __name__=="__main__":audit()
