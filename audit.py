"""Validate the entire usable window. No interpolation of market prices."""
from datetime import date
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from feeds import read, verify, NAMES, CIKS
from sessions import calendar


def require(ok, why):
    if not ok:
        raise ValueError(why)


def dates(values, zone):
    return pd.to_datetime(values, unit="s", utc=True).tz_convert(zone).tz_localize(None).normalize()


def checked(frame, ix, name):
    require(frame.index.is_unique and not frame.index.hasnans, name + " 存在重复或空日期")
    window = frame.loc[(frame.index >= ix[0]) & (frame.index <= ix[-1])].sort_index()
    require(window.index.equals(ix), f"{name} 交易日缺失或多出 {list(ix.symmetric_difference(window.index)[:3])}")
    require(np.isfinite(window).all().all() and (window > 0).all().all(), name + " 存在空值、无穷或非正数")
    return window


def prices(folder, t, ix):
    part = read(folder / f"{t}.yahoo.json")["chart"]["result"][0]
    meta = part["meta"]
    require(meta["symbol"] == t and meta["currency"] == "USD" and
            meta["exchangeTimezoneName"] == "America/New_York" and
            meta["instrumentType"] == ("ETF" if t == "SPY" else "EQUITY"), t + " 行情标识错误")
    idx = dates(part["timestamp"], "America/New_York")
    frame = pd.DataFrame(part["indicators"]["quote"][0], index=idx)
    frame["adj"] = part["indicators"]["adjclose"][0]["adjclose"]
    y = checked(frame[["open","close","low","high","volume","adj"]], ix, t + " Yahoo")
    require(((y.low <= y[["open","close"]].min(axis=1)+.005) &
             (y.high >= y[["open","close"]].max(axis=1)-.005) & (y.low <= y.high)).all(), t+" 日线价格范围异常")
    events = part.get("events", {})
    div = pd.Series(0., index=ix)
    for e in events.get("dividends", {}).values():
        when = dates([e["date"]], "America/New_York")[0]
        if ix[0] <= when <= ix[-1]:
            require(when in ix and 0 < e["amount"] < y.close[when]*.2, t+" 分红异常")
            div[when] += e["amount"]
    # Compare vendor-adjusted gross returns with a cash-on-ex-date reconstruction.
    returns = y.adj.pct_change()
    drift = (returns - ((y.close+div)/y.close.shift()-1)).abs()
    require(drift.max() <= .001 and returns.abs().max() <= .4, t+" 复权、分红或极端收益待复核")
    data = read(folder / f"{t}.nasdaq.json")["data"]
    require(data["symbol"] == t, t+" Nasdaq 标的错误")
    n = pd.DataFrame(data["tradesTable"]["rows"])
    n.index = pd.to_datetime(n.date, format="%m/%d/%Y")
    n["close"] = n.close.str.replace(r"[$,]", "", regex=True).astype(float)
    # Permit only a one-session publication lag. Never overwrite a conflicting price.
    late = len(ix)>1 and n.index.max()==ix[-2] and (folder/f"{t}.check.json").exists()
    ni = ix[:-1] if late else ix
    nq = checked(n[["close"]], ni, t+" Nasdaq").close
    volume = pd.to_numeric(n.volume.str.replace(",",""), errors="coerce").reindex(ni)
    gap = (nq/y.close.loc[ni]-1).abs()
    # Never arbitrate a current quote. Older breaks only pass with corroboration.
    require(abs(nq.iloc[-1]-y.close.loc[ni[-1]]) <= .011 and volume.iloc[-1] > 0,
            f"{t} 最新收盘价或成交量待核对，Nasdaq {nq.iloc[-1]} / Yahoo {y.close.iloc[-1]:.4f}")
    flag = (gap > .001) | ~(volume > 0)
    checks = folder / f"{t}.check.json"
    issues = []
    coverage = 0
    if checks.exists():
        sa = pd.DataFrame(read(checks)["data"])
        sa.index = pd.to_datetime(sa.t, format="%Y-%m-%d")
        sx = ix[(ix >= sa.index.min()) & (ix <= sa.index.max())]
        require(len(sx) >= 1100, t+" 第三方复核覆盖不足")
        sa = checked(sa[["c","a"]], sx, t+" Stock Analysis")
        coverage = len(sa)
        require((sa.c/y.close.loc[sx]-1).abs().max() <= .001 and
                (sa.a.pct_change()-returns.loc[sx]).abs().max() <= .001, t+" 第三方价差或复权收益异常")
        if late:
            require(ix[-1] in sx and abs(sa.c.at[ix[-1]]-y.close.iloc[-1])<=.011 and y.volume.iloc[-1]>0,
                    t+" Nasdaq 晚一天，Yahoo 与 Stock Analysis 未能交叉验证")
        for d in ni[flag]:
            require(d in sx and abs(sa.c[d]/y.close[d]-1) < .0001, f"{t} {d.date()} 无法裁定收盘价")
            issues.append({"date":str(d.date()), "nasdaq":nq[d], "yahoo":round(y.close[d],5), "other":sa.c[d]})
    else:
        require(not flag.any(), t+" 存在历史差异且第三来源不可用")
    return y.adj, {"close":round(y.close.iloc[-1], 2), "nasdaq":None if late else nq.iloc[-1],
                   "alternate":float(sa.c.at[ix[-1]]) if late else None,
                   "gap":gap.max(), "issues":issues, "checked":coverage, "days":len(ix),
                   "dividends":int((div>0).sum()), "splits":len(events.get("splits",{})), "drift":drift.max()}


def fx_rates(folder, ix):
    table = {}
    for cube in ET.parse(folder / "ecb.xml").iterfind(".//{*}Cube[@time]"):
        key = pd.Timestamp(cube.attrib["time"])
        rates = {x.attrib["currency"]:float(x.attrib["rate"]) for x in cube}
        if "CNY" in rates and "USD" in rates:
            require(key not in table and rates["USD"]>0, "ECB 汇率异常")
            table[key] = rates["CNY"]/rates["USD"]
    # Holidays differ. Mark to the latest reference already published, at most 5 days old.
    series = pd.Series(table).sort_index()
    aligned = series.reindex(ix, method="ffill", tolerance=pd.Timedelta(days=5))
    require(aligned.between(3,12).all() and aligned.pct_change().abs().max() < .05, "汇率缺失或跳变")
    d = series.index.asof(ix[-1])
    row = read(folder / "fx.json")["chart"]["result"][0]
    require(row["meta"]["symbol"]=="CNY=X" and row["meta"]["currency"]=="CNY", "汇率币种错误")
    alt = pd.Series(row["indicators"]["quote"][0]["close"],
                    index=dates(row["timestamp"], row["meta"]["exchangeTimezoneName"]))
    require(d in alt and alt.index.is_unique and (ix[-1]-d).days <= 4, "缺少近期同日汇率")
    require(abs(alt[d]/series[d]-1) <= .01, "同日汇率偏差超过 1%")
    return aligned, {"date":str(d.date()), "rate":series[d], "check":alt[d],
                     "nonPublicationDays":int((~ix.isin(series.index)).sum())}


def filing(folder, t, day):
    """Show only latest comparable company-wide profit. Never a historical feature."""
    if t=="SPY":
        return None
    try:
        obj = read(folder / f"{t}.sec.json")
        require(int(obj["cik"])==CIKS[t], "CIK 不符")
        items = obj["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
        facts = [x for x in items if x["form"] in ("10-Q","10-K") and "start" in x and x["filed"]<=day]
        days = lambda x:(date.fromisoformat(x["end"])-date.fromisoformat(x["start"])).days+1
        facts = [x for x in facts if (80<=days(x)<=100 and x["form"]=="10-Q") or
                 (350<=days(x)<=380 and x["form"]=="10-K")]
        cur = max(facts, key=lambda x:(x["end"],x["filed"]))
        age = (date.fromisoformat(day)-date.fromisoformat(cur["end"])).days
        require(0 <= age <= 160 and cur["end"]<=cur["filed"], "报告期过旧")
        prev = [x for x in facts if x["accn"]==cur["accn"] and abs(days(x)-days(cur))<10 and
                350 <= (date.fromisoformat(cur["end"])-date.fromisoformat(x["end"])).days <= 380]
        require(len(prev)==1, "缺同口径上年数")
        accn=cur["accn"]
        return dict(end=cur["end"], filed=cur["filed"], form=cur["form"], income=cur["val"],
                    prior=prev[0]["val"], accession=accn,
                    url=f"https://www.sec.gov/Archives/edgar/data/{CIKS[t]}/{accn.replace('-','')}/{accn}-index.htm")
    except (KeyError, ValueError, TypeError, OSError):
        return None


def audit(folder):
    manifest = verify(folder)
    day = manifest["session"]
    start = pd.Timestamp(day).replace(day=1)-pd.DateOffset(months=117)
    ix = calendar().sessions_in_range(start, day)
    require(str(ix[-1].date())==day, "快照日期不是交易日")
    adj, info = {}, {}
    for t in NAMES:
        adj[t], info[t] = prices(folder, t, ix)
        info[t]["filing"] = filing(folder,t,day)
    fx, rates = fx_rates(folder, ix)
    return pd.DataFrame(adj), fx, info, rates
