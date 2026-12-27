"""Rebuild month-end observations from the same audited files as R1."""
from collections import defaultdict
from datetime import date, timedelta
from math import isfinite, prod

import numpy as np
import pandas as pd

from audit import dates, prices, require
from cashroa.filings import filings
from cashroa.replay import START, NAMES, TICKERS, schedule
from feeds import read
from sessions import calendar
from tech.facts import REVENUE, NET, duration
from tech.market import UNIVERSE, verify

DILUTED = "WeightedAverageNumberOfDilutedSharesOutstanding"
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"
HORIZONS = (1, 3, 6, 12)
FACTORS = {
    "cash_roa": ("质量", "TTM 经营现金流 / 期末资产"),
    "turnover": ("质量", "TTM 营收 / 期末资产"),
    "sales_change": ("成长", "TTM 营收相对一年前月末的增幅"),
    "cfo_change": ("成长", "TTM 经营现金流较一年前月末增量 / 当时资产"),
    "cash_yield": ("估值", "TTM 经营现金流 / 稀释市值代理"),
    "sales_yield": ("估值", "TTM 营收 / 稀释市值代理"),
    "size": ("规模", "月末价格 × 最近申报期稀释加权平均股数，按拆股调整"),
    "momentum": ("动量", "前 12 个月至前 1 个月的复权收益"),
    "recent": ("动量", "最近 1 个月复权收益"),
    "vol": ("风险", "过去 12 个月日收益标准差"),
    "beta": ("风险", "过去 12 个月日收益与 SPY 协方差 / SPY 日收益方差"),
}
EXTRA = {
    "profit_margin": ("质量", "TTM 净利润 / TTM 营收"),
    "net_change": ("成长", "TTM 净利润较一年前月末增量 / 当时资产"),
    "accruals": ("质量", "（TTM 净利润 − TTM 经营现金流）/ 期末资产"),
    "fcf_yield": ("估值", "（TTM 经营现金流 − TTM 购建固定资产付款）/ 稀释市值代理"),
    "yield_change": ("估值", "经营现金流收益率与一年前月末的差额"),
}


def unique(rows, start, end):
    values = {r["val"] for r in rows if r["start"] == start and r["end"] == end}
    return values.pop() if len(values) == 1 else None


def offset(day, n):
    return str(date.fromisoformat(day) + timedelta(days=n))


def trailing(fields, x, fy, tag):
    """Use the exact R1 cash-flow interval, with the same XBRL concept for all legs."""
    now = fields[x["accession"]][tag]
    v = unique(now, x["start"], x["end"])
    if v is not None:
        return v
    if fy is None:
        return None
    annual = unique(fields[fy["accession"]][tag], fy["start"], fy["end"])
    ytd = unique(now, offset(fy["end"], 1), x["end"])
    prior = unique(now, fy["start"], offset(x["start"], -1))
    if None not in (annual, ytd, prior):
        return annual + ytd - prior
    return None


def accounting(folder, ticker, history):
    tree = read(folder / f"{ticker}.sec.json")["facts"]["us-gaap"]
    fields = defaultdict(lambda: defaultdict(list))
    for tag in (*REVENUE, NET, CAPEX, DILUTED):
        unit = "shares" if tag == DILUTED else "USD"
        for item in tree.get(tag, {}).get("units", {}).get(unit, []):
            if item.get("start") and item["end"] <= item["filed"] and isfinite(item["val"]):
                fields[item["accn"]][tag].append(item)
    for x in history:
        if "reason" in x:
            continue
        fy = next((a for a in history if a["url"] == x.get("annualUrl")), None)
        # An issuer may disclose cash directly for 12 months, yet sales only YTD.
        if fy is None and x["form"].startswith("10-Q"):
            fy = next((a for a in reversed(history) if a["form"].startswith("10-K")
                       and "reason" not in a and a["filed"] < x["filed"]
                       and x["start"] <= a["end"] < x["end"]), None)
        if fy:
            x["bridgeUrl"] = fy["url"]
            x["bridgeFiled"] = fy["filed"]
        sales = {k: trailing(fields, x, fy, k) for k in REVENUE}
        values = {v for v in sales.values() if v is not None}
        if len(values) == 1:
            x["sales"] = values.pop()
            x["salesTag"] = "|".join(k for k in sales if sales[k] is not None)
        x["net"] = trailing(fields, x, fy, NET)
        x["capex"] = trailing(fields, x, fy, CAPEX)
        # Single-quarter weighted shares for Q, fiscal-year weighted shares for K.
        lo, hi = (350, 380) if x["form"].startswith("10-K") else (80, 100)
        sh = {(a["start"], a["val"]) for a in fields[x["accession"]][DILUTED]
              if a["end"] == x["end"] and lo <= duration(a) <= hi}
        if len(sh) == 1:
            x["sharesStart"], x["shares"] = sh.pop()


def quote_units(close, splits, row):
    """Yahoo historical closes use final split units. Map shares into those units too."""
    if any(row["end"] < d <= row["filed"] for d in splits):
        return None, "拆股在报表期末与提交日之间，股数单位待核对"
    if (row.get("shares") or 0) <= 0:
        return None, "缺少唯一的正稀释股数"
    # Undo later splits in price, adjust disclosed shares for intervening splits.
    price = close * prod(r for d, r in splits.items() if d > row["signal"])
    shares = row["shares"] * prod(r for d, r in splits.items() if row["filed"] < d <= row["signal"])
    return (price, shares), None


def labels(px, entries, h):
    p = px.loc[entries]
    return p.shift(-h) / p - 1


def build(folder):
    m = verify(folder)
    require(not m["errors"], "输入批次不完整")
    ix = calendar().sessions_in_range(START, m["session"])
    require(str(ix[-1].date()) == m["session"], "非交易日批次")
    px = pd.DataFrame({t: prices(folder, t, ix)[0] for t in TICKERS})
    hist, raw, splits = {}, {}, {}
    for t in NAMES:
        hist[t] = filings(folder, t, m["session"])
        accounting(folder, t, hist[t])
        p = read(folder / f"{t}.yahoo.json")["chart"]["result"][0]
        raw[t] = pd.Series(p["indicators"]["quote"][0]["close"],
                           index=dates(p["timestamp"], "America/New_York"))
        events = p.get("events", {}).get("splits", {}).values()
        splits[t] = {str(dates([v["date"]], "America/New_York")[0].date()):
                     v["numerator"]/v["denominator"] for v in events}
    signals, book = schedule(px, hist)
    entries = list(signals)
    days = sorted({r["signal"] for r in book})
    require(all(pd.Period(d, "M") == pd.Period(days[0], "M") + i for i, d in enumerate(days)),
            "月份不连续")
    for row in book:
        t, d = row["t"], row["signal"]
        row["group"] = UNIVERSE[t][1]
        q, row["unitIssue"] = quote_units(raw[t].at[pd.Timestamp(d)], splits[t], row)
        if q:
            row["price"], row["splitShares"] = q
            row["size"] = q[0] * q[1]
    df = pd.DataFrame(book).sort_values(["signal", "t"]).reset_index(drop=True)
    require((df.filed < df.signal).all() and (df.signal < df.trade).all(), "时点错误")
    require(not df.duplicated(["signal", "t"]).any() and len(df) == len(days)*len(NAMES), "截面异常")
    prev = df.groupby("t")[["cfo", "assets", "sales", "net", "size"]].shift(12)
    df["cash_roa"] = df.cfo / df.assets
    df["turnover"] = df.sales / df.assets
    same_concept = df.salesTag == df.groupby("t").salesTag.shift(12)
    df["sales_change"] = (df.sales / prev.sales - 1).where(same_concept)
    df["cfo_change"] = (df.cfo - prev.cfo) / prev.assets
    df["cash_yield"] = df.cfo / df["size"]
    df["sales_yield"] = df.sales / df["size"]
    df["profit_margin"] = df.net / df.sales
    df["net_change"] = (df.net - prev.net) / prev.assets
    df["accruals"] = (df.net - df.cfo) / df.assets
    df["fcf_yield"] = (df.cfo - df.capex) / df["size"]
    df["yield_change"] = df.cash_yield - prev.cfo / prev["size"]
    df["eps_revision"] = np.nan
    p = px.loc[pd.to_datetime(days), NAMES]
    for name, v in [("recent", p / p.shift() - 1), ("momentum", p.shift() / p.shift(12) - 1)]:
        df[name] = v.to_numpy().ravel()
    for i in range(12, len(days)):
        ret = px.loc[days[i-12]:days[i]].pct_change().iloc[1:]
        mask = df.signal == days[i]
        df.loc[mask, "vol"] = ret[NAMES].std().to_numpy()
        df.loc[mask, "beta"] = (ret.cov().loc[NAMES, "SPY"] / ret.SPY.var()).to_numpy()
    for h in HORIZONS:
        y = labels(px, entries, h)
        df[f"exit{h}"] = df.groupby("t").trade.shift(-h)
        df[f"r{h}"] = y[NAMES].to_numpy().ravel()
        df[f"spy{h}"] = y.SPY.repeat(len(NAMES)).to_numpy()
        require(df[f"r{h}"].isna().equals(df[f"exit{h}"].isna()), "未结算标签异常")
    require(not np.isinf(df[list(FACTORS) + list(EXTRA)].to_numpy()).any(), "无穷因子")
    df["common"] = df[list(FACTORS)].notna().all(axis=1)
    return m, df, len(ix)
