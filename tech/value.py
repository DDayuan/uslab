"""Point-in-time comparisons. A rank is a measure of relative price, never an order."""
from collections import defaultdict
from math import isfinite
import pandas as pd
from audit import dates, require
from feeds import read
from tech.facts import asof, days, pair, valuation, REVENUE, OP
from tech.market import UNIVERSE

WEIGHTS={"pe":.50,"ps":.30,"pb":.20}
CFO="NetCashProvidedByUsedInOperatingActivities"
CAPEX=("PaymentsToAcquirePropertyPlantAndEquipment","PaymentsToAcquireProductiveAssets")
BOOK="StockholdersEquity"
SHARES="CommonStockSharesOutstanding"
COVER="EntityCommonStockSharesOutstanding"


def enrich(folder,t,records):
    tree=read(folder/f"{t}.sec.json")["facts"]
    groups=defaultdict(lambda:defaultdict(list))
    for key in (*REVENUE,OP,CFO,*CAPEX,BOOK,SHARES,COVER):
        taxonomy="dei" if key==COVER else "us-gaap"
        unit="shares" if key in (SHARES,COVER) else "USD"
        for e in tree.get(taxonomy,{}).get(key,{}).get("units",{}).get(unit,[]):
            if e["form"] in ("10-Q","10-K") and e["end"]<=e["filed"] and isfinite(e["val"]):
                groups[e["accn"]][key].append(e)
    for x in records:
        facts=groups[x["accession"]]
        def point(k):
            rows=[e for e in facts[k] if (e["end"]==x["end"] if k!=COVER else x["end"]<=e["end"]<=x["filed"])]
            return rows[0] if len(rows)==1 else {}
        share=point(SHARES) or point(COVER)
        x.update(shares=share.get("val"),sharesDate=share.get("end"),book=point(BOOK).get("val"))
        if not x["epsYtd"]:continue
        annual=x if x["form"]=="10-K" else next((a for a in reversed(records)
            if a["form"]=="10-K" and a["filed"]<x["filed"] and a["epsYtd"] and days(x["epsStart"],a["end"])==1),None)
        if not annual:continue
        def ttm(key):
            def interval(row):
                return [e for e in groups[row["accession"]][key] if e.get("start")==row["epsStart"] and e["end"]==row["end"]]
            year=interval(annual)
            if len(year)!=1:return
            if annual is x:return year[0]["val"]
            comp=pair([i for i in facts[key] if i.get("start")],(x["epsStart"],x["end"]))
            if comp:return year[0]["val"]+comp[0]-comp[1]
        for field,keys in (("ttmSales",REVENUE),("ttmOp",[OP]),("ttmCfo",[CFO]),("ttmCapex",CAPEX)):
            for key in keys:
                v=ttm(key)
                if v is not None:
                    x[field]=v
                    x[field+"Tag"]=key
                    break


def multiples(x,val,price):
    if not x or not val:return {}
    result={"pe":val["pe"]}
    if not (x.get("shares") or 0)>0:return result
    cap=price*x["shares"]
    result.update(cap=cap)
    for name,tag in (("ps","ttmSales"),("pb","book"),("priceOp","ttmOp")):
        if (x.get(tag) or 0)>0:result[name]=cap/x[tag]
    if "ttmCfo" in x and "ttmCapex" in x:
        result["fcf"]=x["ttmCfo"]-x["ttmCapex"]
        result["fcfYield"]=result["fcf"]/cap
    return result


def rank_values(data):
    rows=pd.DataFrame.from_dict(data,orient="index").reindex(columns=list(WEIGHTS)).dropna()
    rows=rows[(rows>0).all(axis=1)]
    if len(rows)<2:return {}
    points=100*(len(rows)-rows.rank(method="average"))/(len(rows)-1)
    points["mix"]=points[list(WEIGHTS)]@pd.Series(WEIGHTS)
    points["noBook"]=(points.pe*.625+points.ps*.375)
    return points.to_dict("index")


def panel(folder,adj,records,ks,assets):
    """Restore the price in contemporaneous share units, undoing only later splits."""
    cross={k:{} for k in ks}
    for t in UNIVERSE:
        data=read(folder/f"{t}.yahoo.json")["chart"]["result"][0]
        raw=pd.Series(data["indicators"]["quote"][0]["close"],index=dates(data["timestamp"],"America/New_York"))
        events=data.get("events",{}).get("splits",{}).values()
        splits={str(dates([v["date"]],"America/New_York")[0].date()):v["numerator"]/v["denominator"] for v in events}
        for k in ks:
            d=adj.index[k]
            if pd.isna(adj[t].iloc[k]):continue
            day=str(d.date())
            price=float(raw.at[d])
            for dt,ratio in splits.items():
                if dt>day:price*=ratio
            if k==len(adj)-1:
                require(abs(price-assets[t]["close"])<.011,t+" 估值价格与行情不一致")
                price=assets[t]["close"]
            x=asof(records[t],day)
            val=valuation(records[t],day,price,splits)
            cross[k][t]=multiples(x,val,price)
    strategies={n:{} for n in ("mix","pe","noBook","eligible")}
    counts=[]
    for k in sorted(ks):
        ranks=rank_values(cross[k])
        if k==len(adj)-1:
            for t in UNIVERSE:
                assets[t].update(multiples=cross[k].get(t,{}),points=ranks.get(t))
            continue
        counts.append(len(ranks))
        for metric in strategies:
            if metric=="eligible":
                strategies[metric][k]=[1/len(ranks) if t in ranks else 0. for t in UNIVERSE]
                continue
            best=sorted(ranks,key=lambda t:(-ranks[t][metric],t))[:5]
            strategies[metric][k]=[.2 if t in best else 0. for t in UNIVERSE]
    return strategies,dict(min=min(counts),max=max(counts),n=len(counts),latest=len(ranks))
