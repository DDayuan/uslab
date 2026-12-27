"""SEC Companyfacts. Use matched comparatives from one filing with a one-day publication lag."""
from datetime import date
from collections import defaultdict
import math

from feeds import read
from tech.market import UNIVERSE
from audit import require

REVENUE=("RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet",
         "RevenueFromContractWithCustomerIncludingAssessedTax")
OP="OperatingIncomeLoss"
EPS="EarningsPerShareDiluted"
NET="NetIncomeLoss"


def days(a,b):
    return (date.fromisoformat(a)-date.fromisoformat(b)).days


def duration(x):
    return days(x["end"],x["start"])+1


def pair(items,period):
    # Comparatives must have the same tag, form, period length and accession.
    x=[v for v in items if (v["start"],v["end"])==period]
    if len(x)!=1:return None
    old=[v for v in items if 350<=days(x[0]["end"],v["end"])<=380 and abs(duration(x[0])-duration(v))<=9]
    return (x[0]["val"],old[0]["val"]) if len(old)==1 else None


def filings(folder,t):
    raw=read(folder/f"{t}.sec.json")
    cik=UNIVERSE[t][2]
    require(int(raw["cik"])==cik,t+" SEC 标识错误")
    g=raw["facts"]["us-gaap"]
    by=defaultdict(lambda:defaultdict(list))
    for key in [*REVENUE,OP,EPS,NET]:
        unit="USD/shares" if key==EPS else "USD"
        for x in g.get(key,{}).get("units",{}).get(unit,[]):
            if x.get("form") not in ("10-Q","10-K") or not x.get("start") or x["end"]>x["filed"]:
                continue
            if math.isfinite(x["val"]):
                by[(x["filed"],x["accn"],x["form"])][key].append(x)
    records=[]
    for (filed,accn,form),facts in sorted(by.items()):
        annual=form=="10-K"
        end=max(x["end"] for group in facts.values() for x in group)
        spans=[(x["start"],end) for x in facts[OP] if x["end"]==end and
               ((350<=duration(x)<=380) if annual else (80<=duration(x)<=100))]
        if not spans:continue
        period=spans[0]
        op=pair(facts[OP],period)
        sales=next((pair(facts[k],period) for k in REVENUE if pair(facts[k],period)),None)
        if not op or not sales or min(sales)<=0:continue
        net=pair(facts[NET],period)
        eps=[e for e in facts[EPS] if e["end"]==end]
        eps_ytd=None
        if eps:
            longest=max(eps,key=duration)
            wanted={"Q1":91,"Q2":182,"Q3":273,"FY":365}.get(longest.get("fp"),0)
            if abs(duration(longest)-wanted)<15:
                eps_ytd=pair(facts[EPS],(longest["start"],end))
        rec={"end":end,"filed":filed,"form":form,"sales":sales[0],"salesPrior":sales[1],
             "growth":sales[0]/sales[1]-1,"op":op[0],"opPrior":op[1],
             "opGrowth":(op[0]/op[1]-1 if op[1]>0 else None),
             "margin":op[0]/sales[0],"marginPrior":op[1]/sales[1],
             "net":net[0] if net else None,"netPrior":net[1] if net else None,
             "epsYtd":eps_ytd,"epsStart":longest["start"] if eps_ytd else None,
             "accession":accn,
             "url":f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-','')}/{accn}-index.htm"}
        records.append(rec)
    return records


def asof(records,day):
    usable=[x for x in records if x["filed"]<day and 0<=days(day,x["end"])<=160]
    if not usable:return None
    return max(usable,key=lambda v:(v["end"],v["filed"]))


def valuation(records,day,close,splits):
    """Approximate TTM EPS with reported YTD and FY figures. No cross-split splicing."""
    x=asof(records,day)
    if not x or not x["epsYtd"]:return None
    fy=x
    eps=x["epsYtd"][0]
    if x["form"]=="10-Q":
        fy=next((a for a in reversed(records) if a["form"]=="10-K" and a["filed"]<x["filed"]
                 and a["epsYtd"] and days(x["epsStart"],a["end"])==1),None)
        if not fy:return None
        eps+=fy["epsYtd"][0]-x["epsYtd"][1]
    if any(fy["filed"]<=s<=day for s in splits) or eps<=0:return None
    return {"eps":round(eps,4),"pe":close/eps,"annual":fy["url"],"annualFiled":fy["filed"]}
