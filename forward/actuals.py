"""As-of SEC shares and nine-month sales for the forward model, both in billions.

Inputs are the SEC and Yahoo payloads in a verified tech.market snapshot.
Same-day filings are allowed for after-close research, never for intraday replay.
"""
from datetime import date
from math import isfinite
from pathlib import Path

from audit import dates, require
from feeds import read
from tech.facts import REVENUE, days, duration
from tech.market import UNIVERSE


FOURTH_QUARTER = frozenset(("NVDA", "AMD", "TXN", "INTC", "ANET", "AMZN", "META"))


def _splits(chart, day):
    result = {}
    for event in chart.get("events", {}).get("splits", {}).values():
        when = dates([event["date"]], "America/New_York")[0].date().isoformat()
        if when > day:
            continue
        a, b = event["numerator"], event["denominator"]
        require(when not in result and 0 < a and 0 < b and isfinite(a/b), "拆股事件异常")
        # The Kyndryl distribution adjusted IBM prices but left IBM shares unchanged.
        # https://www.ibm.com/investor/services/faqs-about-the-kyndryl-holdings-inc-distribution
        if chart["meta"]["symbol"] == "IBM" and when == "2021-11-04" and a/b == 1.046:
            continue
        result[when] = a / b
    return result


def actuals(folder, t, day):
    folder = Path(folder)
    day = date.fromisoformat(day).isoformat()
    raw = read(folder / f"{t}.sec.json")
    chart = read(folder / f"{t}.yahoo.json")["chart"]["result"][0]
    cik = UNIVERSE[t][2]
    require(int(raw["cik"]) == cik and chart["meta"]["symbol"] == t, t + " 来源标识错误")
    tree = raw["facts"]

    def entries(key, unit):
        group = "dei" if key == "EntityCommonStockSharesOutstanding" else "us-gaap"
        rows = tree.get(group, {}).get(key, {}).get("units", {}).get(unit, [])
        return [x for x in rows if x["form"] in ("10-Q", "10-K", "10-Q/A", "10-K/A")
                and x["end"] <= x["filed"] <= day and isfinite(x["val"])]

    # Pin every item to one report. A cover date can be weeks after its financial period.
    revenue = [x for tag in REVENUE for x in entries(tag, "USD") if x.get("start")]
    anchors = entries("Assets", "USD") + entries("NetIncomeLoss", "USD") + revenue
    require(bool(anchors), t + " 缺少已披露财报")
    end, filed, accn = max((x["end"], x["filed"], x["accn"]) for x in anchors)
    require(days(day, end) <= 160, t + " 财报滞后超过 160 天")
    splits = _splits(chart, day)

    shares = None
    for tag, label in (
        ("CommonStockSharesOutstanding", "期末流通在外普通股总数"),
        ("EntityCommonStockSharesOutstanding", "申报封面流通在外普通股总数"),
        ("WeightedAverageNumberOfDilutedSharesOutstanding", "缺总股数，用加权平均稀释股数估算"),
    ):
        rows = [x for x in entries(tag, "shares") if x["accn"] == accn and x["val"] > 0]
        if tag.startswith("Weighted"):
            # Prefer the standalone quarter to YTD. Annual filings report FY averages.
            rows = [x for x in rows if x["end"] == end and x.get("start") and
                    (80 <= duration(x) <= 100 if x["form"].startswith("10-Q")
                     else 350 <= duration(x) <= 380)]
        elif tag.startswith("Entity"):
            rows = [x for x in rows if end <= x["end"] <= filed]
        else:
            rows = [x for x in rows if x["end"] == end]
        if not rows:
            continue
        stamp = max(x["end"] for x in rows)
        values = {x["val"] for x in rows if x["end"] == stamp}
        # A filing issued after a split may restate historical counts. Prefer its
        # post-split cover count, avoiding an unverifiable second conversion.
        if len(values) != 1 or any(stamp < d <= filed for d in splits):
            continue
        shares = values.pop()/1e9
        note = label
        if tag.startswith("Weighted"):
            note += f"（{rows[0]['start']} 至 {stamp}）"
        for d, factor in sorted(splits.items()):
            if d > filed:
                shares *= factor
                note += f"，按 {d} 拆并股乘以 {factor:g}"
        break
    require(shares is not None and isfinite(shares) and shares > 0, t + " 缺可验证股数")

    nine = None
    if t in FOURTH_QUARTER:
        values = {x["val"] for x in revenue if x["accn"] == accn and x["end"] == end
                  and x["form"].startswith("10-Q") and x.get("fp") == "Q3"
                  and 260 <= duration(x) <= 286}
        require(len(values) <= 1, t + " 前九个月营收口径不一致")
        if values:
            nine = values.pop()/1e9
            require(nine > 0, t + " 前九个月营收异常")
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/{accn}-index.htm"
    return dict(shares=shares, sharesNote=note, sharesDate=stamp, filingEnd=end, url=url, nineMonths=nine)
