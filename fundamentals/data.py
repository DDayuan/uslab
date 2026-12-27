"""Offline input validation, SEC period matching and as-of factor panels."""
from collections import defaultdict
from math import isfinite
from unittest.mock import patch
import numpy as np
import pandas as pd
from audit import dates, checked, require, prices
from cashroa import filings as sec
from cashroa.replay import START
from factorlab.data import accounting, trailing, quote_units, labels, HORIZONS
from feeds import read
from forward.actuals import _splits
from sessions import calendar, month_ends, next_session, completed
from tech.facts import REVENUE, OP, duration, pair, days
from tech.market import CACHE, verify as verify_prior
from .collect import ALL, UNIVERSE, EXTRA, verify

BASE=CACHE/"20261216T002545-retry"
METRICS={
 "quality": ("质量","经营现金回报","经营现金流 ÷ 期末资产"),
 "growth": ("成长","同报告营收同比","本期收入 ÷ 上年同期收入 − 1。季报取单季，年报取全年"),
 "value": ("估值","经营现金收益率","经营现金流 ÷ 稀释市值代理"),
 "margin": ("质量","营业利润率","营业利润 ÷ 营收"),
 "cashMargin": ("质量","经营现金流率","经营现金流 ÷ 营收"),
 "profitability": ("质量","资产净利率","净利润 ÷ 期末资产"),
 "conversion": ("质量","现金与利润差","（经营现金流 − 净利润）÷ 期末资产"),
 "turnover": ("质量","资产周转","营收 ÷ 期末资产，单位为次"),
 "earningsChange": ("成长","利润增量","（本期净利润 − 上年同期净利润）÷ 期末资产。期间同营收同比"),
 "marginChange": ("成长","营业利润率变化","本期营业利润率 − 上年同期营业利润率。期间同营收同比"),
 "cashChange": ("成长","现金流增量","（经营现金流 − 一年前同财季末的滚动经营现金流）÷ 当时资产"),
 "salesYield": ("估值","营收收益率","营收 ÷ 稀释市值代理"),
 "earningsYield": ("估值","盈利收益率","净利润 ÷ 稀释市值代理"),
 "fcfYield": ("估值","自由现金收益率","（经营现金流 − 购建固定资产付款）÷ 稀释市值代理"),
 "investment": ("投入","资本开支强度","购建固定资产付款 ÷ 营收。高投入的方向未定"),
}
COMPONENTS=("quality","growth","value")

def market(folder,t,ix,old_ix):
    q=read(folder/(t+".yahoo.json"))["chart"]["result"][0]
    meta=q["meta"]
    require(meta["symbol"]==t and meta["currency"]=="USD" and meta["exchangeTimezoneName"]=="America/New_York"
            and meta["instrumentType"]==("ETF" if t=="SPY" else "EQUITY"),"行情标识错误 "+t)
    y=pd.DataFrame(q["indicators"]["quote"][0],index=dates(q["timestamp"],"America/New_York"))
    y["adj"]=q["indicators"]["adjclose"][0]["adjclose"]
    y=checked(y[["close","adj","volume"]],ix,t)
    s=pd.DataFrame(read(folder/(t+".check.json"))["data"])
    s.index=pd.to_datetime(s.t)
    s=checked(s[["c","a"]],ix,t)
    gap=(s.c/y.close-1).abs().max()
    ret=(s.a.pct_change()-y.adj.pct_change()).abs().max()
    require(gap<=.001 and ret<=.001 and abs(s.c.iloc[-1]-y.close.iloc[-1])<=.011,t+" 两源行情冲突")
    previous=None
    if t not in EXTRA:
        original=prices(BASE,t,old_ix)[0]
        previous=(original.pct_change()-y.adj.loc[old_ix].pct_change()).abs().max()
        require(previous<=.001,t+" 历史批次收益冲突")
    return y,_splits(q,str(ix[-1].date())),dict(gap=gap,ret=ret,previous=previous,otherClose=s.c.iloc[-1])

def supplement(folder,t,records):
    accounting(folder,t,records)
    tree=read(folder/f"{t}.sec.json")["facts"]["us-gaap"]
    fields=defaultdict(lambda:defaultdict(list))
    for k in (*REVENUE,OP,"NetIncomeLoss","PaymentsToAcquireProductiveAssets"):
        for r in tree.get(k,{}).get("units",{}).get("USD",[]):
            if r.get("start") and r["end"]<=r["filed"] and isfinite(r["val"]):
                fields[r["accn"]][k].append(r)
    for x in records:
        if "reason" in x:continue
        fy=next((a for a in records if a["url"]==x.get("bridgeUrl")),None)
        x["operating"]=trailing(fields,x,fy,OP)
        x["productive"]=trailing(fields,x,fy,"PaymentsToAcquireProductiveAssets")
        annual=x["form"].startswith("10-K")
        bounds=(350,380) if annual else (80,100)
        items=fields[x["accession"]]
        valid={}
        for k in REVENUE:
            for row in items[k]:
                if row["end"]!=x["end"] or not bounds[0]<=duration(row)<=bounds[1]:continue
                span=(row["start"],row["end"])
                nums=pair(items[k],span)
                if nums and nums[1]>0:valid[span,*nums]=k
        if len(valid)==1:
            (span,a,b),tag=next(iter(valid.items()))
            x.update(growth=a/b-1,periodStart=span[0],periodSales=a,priorSales=b,periodTag=tag)
            net=pair(items["NetIncomeLoss"],span)
            op=pair(items[OP],span)
            if net:x["earningsChange"]=(net[0]-net[1])/x["assets"]
            if op and a>0:x["marginChange"]=op[0]/a-op[1]/b
        prior=[a for a in records if "reason" not in a and a["filed"]<x["filed"]
               and 350<=days(x["end"],a["end"])<=380 and a["form"][:4]==x["form"][:4]]
        if prior:
            p=prior[-1]
            x.update(cashChange=(x["cfo"]-p["cfo"])/p["assets"],priorUrl=p["url"])

def observation(history,t,d,trade,y,splits):
    available=[v for v in history if v["filed"]<d]
    if not available:return dict(t=t,signal=d,trade=trade,issue="无历史申报")
    v=max(available,key=lambda a:(a["end"],a["filed"],a["accession"]))
    if v.get("reason") or days(d,v["end"])>160:
        return dict(t=t,signal=d,trade=trade,issue=v.get("reason","期末距信号超过原数据核验的 160 天"),url=v["url"])
    x=dict(v,signal=d,trade=trade,group=ALL[t][1])
    raw=y.close.at[pd.Timestamp(d)]
    units,x["unitIssue"]=quote_units(raw,splits,x)
    x["price"]=raw*np.prod([r for day,r in splits.items() if day>d])
    if units:x.update(splitShares=units[1],capital=units[0]*units[1])
    return x

def indicators(df):
    df=df.copy()
    df["quality"]=df.cfo/df.assets
    df["value"]=df.cfo/df.capital
    df["margin"]=df.operating/df.sales
    df["cashMargin"]=df.cfo/df.sales
    df["profitability"]=df.net/df.assets
    df["conversion"]=(df.cfo-df.net)/df.assets
    df["turnover"]=df.sales/df.assets
    df["salesYield"]=df.sales/df.capital
    df["earningsYield"]=df.net/df.capital
    df["fcfYield"]=(df.cfo-df.capex)/df.capital
    df["investment"]=df.capex/df.sales
    require(not np.isinf(df[list(METRICS)].to_numpy()).any(),"指标不允许无穷值")
    return df

def build(folder):
    m=verify(folder)
    day=m["session"]
    require(not m["errors"] and completed(m["started"])==completed(m["finished"])==day,"批次不完整或时点不符")
    old=verify_prior(BASE)
    ix=calendar().sessions_in_range(START,day)
    old_ix=ix[ix<=old["session"]]
    dateset=[(str(ix[i].date()),str(ix[i+1].date())) for i in month_ends(ix) if i+1<len(ix)]
    require(all(next_session(d)==trade for d,trade in dateset),"执行日缺失")
    hist,quotes,checks,rows={},{},{},[]
    for t in ["SPY",*ALL]:
        y,splits,checks[t]=market(folder,t,ix,old_ix)
        quotes[t]=y.adj
        if t=="SPY":continue
        # Only this single-threaded offline reader sees the expanded CIK registry.
        # The live market universe is never mutated.
        with patch.object(sec,"UNIVERSE",ALL):
            hist[t]=sec.filings(folder,t,day)
        supplement(folder,t,hist[t])
        rows.extend(observation(hist[t],t,d,trade,y,splits) for d,trade in [*dateset,(day,None)])
    px=pd.DataFrame(quotes)
    df=indicators(pd.DataFrame(rows)).sort_values(["signal","t"]).reset_index(drop=True)
    require((df.filed.isna()|(df.filed<df.signal)).all() and not df.duplicated(["signal","t"]).any(),"申报时点冲突")
    entries=pd.to_datetime([b for a,b in dateset])
    past=df[df.trade.notna()].copy()
    for h in HORIZONS:
        f=labels(px,entries,h)
        past[f"exit{h}"]=past.groupby("t").trade.shift(-h)
        past[f"r{h}"]=f[sorted(ALL)].to_numpy().ravel()
        require(past[f"r{h}"].isna().equals(past[f"exit{h}"].isna()),"持有期错位")
    return m,px,past,df[df.trade.isna()].copy(),hist,checks
