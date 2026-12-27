"""Export recent month-end multiples in contemporaneous share units for an audited batch."""
from pathlib import Path
import csv
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
from feeds import read,ROOT
from sessions import month_ends
from audit import dates
from tech.market import CACHE,UNIVERSE
from tech.server import POINTER
from tech.strategy import market
from tech.value import multiples
from tech.facts import asof,valuation


def export(folder):
    adj,_,_,assets,facts=market(folder)
    days=adj.index
    indices=[i for i in month_ends(days) if i<len(days)-1][-60:]
    target=ROOT/("估值历史-"+str(days[-1].date())+".csv")
    with target.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["代码","美东日期","当时股价美元","PE","PS","PB","市值/营业利润","现金流/市值","SEC披露日期","申报","批次"])
        for t in UNIVERSE:
            obj=read(folder/f"{t}.yahoo.json")["chart"]["result"][0]
            raw=pd.Series(obj["indicators"]["quote"][0]["close"],index=dates(obj["timestamp"],"America/New_York"))
            events=obj.get("events",{}).get("splits",{}).values()
            splits={str(dates([v["date"]],"America/New_York")[0].date()):v["numerator"]/v["denominator"] for v in events}
            rows=[]
            for k in indices+[len(days)-1]:
                if pd.isna(adj[t].iloc[k]):continue
                day=str(days[k].date())
                price=raw.at[days[k]]
                for d,r in splits.items():
                    if d>day:price*=r
                if k==len(days)-1:price=assets[t]["close"]
                x=asof(facts[t],day)
                v=valuation(facts[t],day,price,splits)
                m=multiples(x,v,price)
                w.writerow([t,day,round(price,4),*[m.get(key) for key in ("pe","ps","pb","priceOp","fcfYield")],
                            (x or {}).get("filed"),(x or {}).get("url"),folder.name])
                rows.append(m)
            if t in ("TSLA","NVDA","GOOGL","CRM","ADBE","MU","AAPL","AMZN","MSFT","CSCO"):
                frame=pd.DataFrame(rows[:-1])
                print(t,end=" ")
                for key in ("pe","ps","pb","priceOp","fcfYield"):
                    if key not in rows[-1] or key not in frame:continue
                    hist=frame[key].dropna()
                    print(f"{key}={rows[-1][key]:.4f} med={hist.median():.4f} <= {sum(hist<=rows[-1][key])}/{len(hist)}",end="  ")
                print()
    print(target)

if __name__=="__main__":
    folder=(CACHE/(sys.argv[1] if len(sys.argv)>1 else read(POINTER)["id"])).resolve()
    if folder.parent!=CACHE.resolve():raise ValueError("批次目录错误")
    export(folder)
