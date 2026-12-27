"""Match SEC US-GAAP periods without restating previously available data."""
from datetime import date,timedelta
from math import isfinite
from collections import defaultdict
from feeds import read
from tech.market import UNIVERSE
from audit import require
from tech.facts import duration

CFO="NetCashProvidedByUsedInOperatingActivities"

def filings(folder,t,day):
    obj=read(folder/(t+".sec.json"))
    cik=UNIVERSE[t][2]
    require(int(obj["cik"])==cik,"CIK "+t)
    indexed=defaultdict(lambda:{"Assets":[],CFO:[]})
    for field in (CFO,"Assets"):
        for x in obj["facts"]["us-gaap"][field]["units"]["USD"]:
            if x["form"] not in ("10-K","10-Q","10-Q/A","10-K/A") or x["filed"]>day:continue
            if x["end"]>x["filed"] or not isfinite(x["val"]):continue
            indexed[x["filed"],x["accn"],x["form"]][field].append(x)
    history=[]
    for (filed,acc,form),fields in sorted(indexed.items()):
        assets,flows=fields["Assets"],fields[CFO]
        if not assets:continue
        end=max(x["end"] for x in assets)
        asset={x["val"] for x in assets if x["end"]==end}
        seq=[x for x in flows if x["end"]==end and x.get("start")]
        if form.endswith("/A") and not seq:continue
        link=f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-','')}/{acc}-index.htm"
        rec=dict(t=t,filed=filed,accession=acc,form=form,end=end,url=link)
        if len(asset)!=1 or min(asset)<=0 or not seq:
            history.append(dict(rec,reason="无同期唯一字段"))
            continue
        balance=asset.pop()
        # A complete fiscal year or a directly reported TTM (e.g. Amazon).
        annual=[x for x in seq if 350<=duration(x)<=380]
        if annual:
            if len(set((x["start"],x["val"]) for x in annual))!=1:
                history.append(dict(rec,reason="年流量歧义"))
                continue
            start=annual[0]["start"]
            cfo=annual[0]["val"]
            evidence=dict(method="直接披露",start=start)
        else:
            # Fiscal YTD starts one day after the latest filed fiscal year-end.
            matches=[]
            for fy in reversed(history):
                if not fy["form"].startswith("10-K") or "reason" in fy or fy["end"]>=end:continue
                start=str(date.fromisoformat(fy["end"])+timedelta(days=1))
                cur={x["val"] for x in seq if x["start"]==start}
                if not cur:continue
                prev={(x["end"],x["val"]) for x in flows if x.get("start")==fy["start"] and
                      350<=(date.fromisoformat(end)-date.fromisoformat(x["end"])).days<=380}
                if len(cur)==1 and len(prev)==1:
                    old_end,old=prev.pop()
                    matches.append((fy,cur.pop(),old_end,old))
                break
            if len(matches)!=1:
                history.append(dict(rec,reason="无可核对的年报和同口径累计数"))
                continue
            fy,cur,old_end,old=matches[0]
            cfo=fy["cfo"]+cur-old
            evidence=dict(method="年报加本年累计减上年同期",start=str(date.fromisoformat(old_end)+timedelta(days=1)),
                          annualFiled=fy["filed"],annualUrl=fy["url"],fyCash=fy["cfo"],current=cur,prior=old)
        history.append(dict(rec,assets=balance,cfo=cfo,ratio=cfo/balance,**evidence))
    return history

def panel(history,day):
    rows=[]
    for t,records in history.items():
        options=[x for x in records if x["filed"]<day]
        if not options:raise ValueError(t+" 无历史申报 "+day)
        x=max(options,key=lambda a:(a["end"],a["filed"],a["accession"]))
        if "reason" in x or (date.fromisoformat(day)-date.fromisoformat(x["end"])).days>160:
            raise ValueError(f"{t} {day} {x['end']} {x.get('reason','申报期过旧')} {x['accession']}")
        rows.append(x)
    return sorted(rows,key=lambda x:(-x["ratio"],x["t"]))
