"""Separate forecast-target date, source's as-of label and time of first local observation."""
from datetime import datetime
from decimal import Decimal
import re
import sys
from zoneinfo import ZoneInfo

from audit import require
from feeds import read, digest
from forward.consensus import clean, us_day
from tech.market import CACHE, UNIVERSE
from .public import HERE, ROOT, DATASETS, BROAD, audit_file
from .fetch import FILES, PINS, RELEASES, SEC


def check(name, expected, log):
    path = ROOT / name
    receipt = audit_file(path)
    require(receipt["url"] == expected, "来源不符 "+name)
    log[name] = receipt
    return path


def money(s):
    if s in ("—", "-", "N/A"):
        return None
    m = re.fullmatch(r"(-?)\$(-?[\d,]+(?:\.\d+)?)",s)
    require(m is not None, "EPS 未知单位 "+s)
    return float(Decimal((m[1]+m[2]).replace(",","")))


def read_gng(t, text, received):
    title = clean(re.search(r"<title>(.*?)</title>",text,re.S)[1])
    require(re.search(r"\b"+re.escape(t)+r"\b",title), "标识不符 "+t)
    m = re.search(r"Last updated: (\w+ \d+, \d{4} at \d+:\d+ [AP]M) ET",clean(text))
    require(m, "缺少页面时间 "+t)
    at = datetime.strptime(m[1],"%b %d, %Y at %I:%M %p").replace(tzinfo=ZoneInfo("America/New_York"))
    require(at <= datetime.fromisoformat(received), "来源时间超前")
    tables=[]
    for tb in re.findall(r"<table\b.*?</table>",text,re.S):
        tables.append([[clean(c) for c in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>",r,re.S)]
                       for r in re.findall(r"<tr\b.*?</tr>",tb,re.S)])
    def match(header):
        matches=[tb[1:] for tb in tables if tb and tb[0]==header]
        require(len(matches)==1,t+" 预期表缺少或重复")
        return matches[0]
    annual=match(["Fiscal year ending","EPS consensus","EPS range","EPS analysts",
                  "Revenue consensus","Revenue range","Rev. analysts"])
    trend=match(["Period","Now","7 days ago","30 days ago","60 days ago","90 days ago","Change"])
    counts=match(["Period","Up 30 days","Down 30 days"])
    require(len({r[0] for r in counts})==len(counts), "重复的修订期")
    result=[]
    for end,eps,_,n,revenue,_,nr in annual:
        label="Fiscal year ending "+end
        history=[r for r in trend if r[0]==label]
        require(len(history)==1 and len(history[0])==7 and history[0][1]==eps, "EPS 表冲突 "+t)
        revisions=next((r for r in counts if r[0]==label),None)
        values=[money(v) for v in history[0][1:6]]
        current,old=values[0],values[-1]
        result.append(dict(t=t, updated=at.isoformat(), collected=received, end=us_day(end).isoformat(),
                           eps=current, ago7=values[1], ago30=values[2], ago60=values[3], ago90=old,
                           change90=current/old-1 if old and old>0 and current is not None else None,
                           up30=int(revisions[1]) if revisions else None,
                           down30=int(revisions[2]) if revisions else None,
                           epsCoverage=int(n),salesText=revenue,salesCoverage=int(nr),
                           epsBasis=None,pointInTime=False))
    require(len(result)==2 and result[0]["end"]<result[1]["end"],t+" 财年异常")
    return result


def gng(log):
    out=[]
    for t in sorted(UNIVERSE):
        name="gng-20261217/"+t+".html"
        url="https://www.gngresearch.com/stock/"+t+"/forecast/"
        path=check(name,url,log)
        for row in read_gng(t,path.read_text(encoding="utf-8"),log[name]["received"]):
            out.append(dict(row,url=url,sha256=log[name]["sha256"]))
    return out


def company_sources(log):
    ev=read(HERE/"evidence.json")
    require(len(ev["tesla"])==4,"发布次数异常")
    for r,term in zip(ev["tesla"],RELEASES):
        require(r["source"]=="https://ir.tesla.com/press-release/earnings-consensus-"+term and
                r["fy"]==2026 and r["t"]=="TSLA", "季度或财年错位")
        for f in r["fields"].values():
            require(f["stdev"]>=0 and f["inputs"]>0,"统计项异常")
    days=[r["published"] for r in ev["tesla"]]
    require(days==sorted(set(days)),"发布日期不连续或重复")
    nv=ev["nvidia"]
    require(nv["source"]==SEC,"SEC 链接有误")
    folder=CACHE/"20261216T002545-retry"
    sec=read(folder/"manifest.json")["files"]["NVDA.sec.json"]
    file=folder/"NVDA.sec.json"
    require(sec["sha256"]==digest(file.read_bytes()) and sec["url"]==
            "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json","SEC 摘要不符")
    log["NVDA.sec.json"]=sec
    obj=read(file)
    require(int(obj["cik"])==1045810,"SEC 主体有误")
    def annual(k):
        v=[r for r in obj["facts"]["us-gaap"][k]["units"]["USD"] if
           r["accn"]==nv["accession"] and r["end"]==nv["end"] and
           r.get("start")=="2025-01-27" and r["form"]=="10-K"]
        require(len(v)==1, k+" 年度口径待核")
        return v[0]
    src=check("broad-nvda.html",BROAD,log).read_text(encoding="utf-8")
    txt=clean(re.sub(r"<(script|style)\b.*?</\1>"," ",src,flags=re.S))
    require("NVDA" in txt and "2026财年数据中心收入占比达88.33%" in txt
            and "2026年半年报收入占比达88.33%" in txt,"简报口径变化")
    comps=[]
    for k,label,pattern in [
            ("Revenues","营收",r"FY2026的([\d,]+\.\d+)亿美元"),
            ("NetIncomeLoss","净利润",r"归母净利润从[\d.,]+亿美元增至([\d,]+\.\d+)亿美元"),
            ("NetCashProvidedByUsedInOperatingActivities","经营现金流",r"经营活动现金流净额由[\d.,]+亿美元增至([\d,]+\.\d+)亿美元")]:
        value=float(re.search(pattern,txt)[1].replace(",",""))
        record=annual(k)
        comps.append(dict(name=label,sec=record["val"]/1e8,brief=value,unit="亿美元"))
    require(comps[0]["sec"]==nv["totalMillion"]/100, "10-K 与 Companyfacts 不符")
    comps.append(dict(name="数据中心收入占比",unit="%",brief=88.33,
                      sec=nv["dataCenterMillion"]/nv["totalMillion"]*100))
    return dict(evidence=ev,comparison=comps,secFiled=annual("Revenues")["filed"],
                brief=BROAD,briefPublished=re.search(r'<time datetime="([^"]+)',src)[1][:10])


def parquet(log):
    # Isolate the optional reader from the live environment. Read only local pinned Parquets.
    sys.path.insert(0,str(ROOT/"libs"))
    import duckdb
    db=duckdb.connect(config={"autoinstall_known_extensions":"false","autoload_known_extensions":"false"})
    stats=[]
    for key,repo in DATASETS.items():
        base="https://huggingface.co/api/datasets/"+repo
        tree=read(check(key+"-tree.json",base+"/tree/"+PINS[key]+"/"+FILES[key][0].split('/')[0],log))
        info=read(check(key+".json",base,log))
        commits=read(check(key+"-commits.json",base+"/commits/main",log))
        published=next(c["date"] for c in commits if c["id"]==PINS[key])
        for remote in FILES[key]:
            name=key+"/"+remote.split("/")[-1]
            url=f"https://huggingface.co/datasets/{repo}/resolve/{PINS[key]}/{remote}"
            path=check(name,url,log)
            lfs=next(o["lfs"] for o in tree if o["path"]==remote)
            require(lfs["oid"]==log[name]["sha256"] and lfs["size"]==path.stat().st_size,
                    "远端 LFS 摘要不符 "+name)
            view=key+"_"+path.stem
            db.read_parquet(str(path)).create_view(view)
            records=db.execute(f"select count(*), count(distinct symbol) from {view} where symbol in (select unnest(?))",
                               [sorted(UNIVERSE)]).fetchone()
            stats.append(dict(dataset=repo,filename=name,license=info["cardData"]["license"],
                              commit=published,records=records[0],tickers=records[1],url=url,
                              sha256=lfs["oid"]))
    def query(sql):
        result=db.execute(sql,[sorted(UNIVERSE)])
        cols=[d[0] for d in result.description]
        rows=[]
        for row in result.fetchall():
            item=dict(zip(cols,row))
            require(item["currency"]=="USD","票据币种异常")
            item["pointInTime"]=False
            rows.append(item)
        return rows
    samples=query("""
      select t.symbol as t,t.period,t.currency,cast(t.report_date as varchar) as sourceDay,
             t.current_estimate as eps,t.days_7_ago as ago7,t.days_30_ago as ago30,
             t.days_60_ago as ago60,t.days_90_ago as ago90,
             e.avg_estimate as otherEPS,r.avg_estimate as sales,
             case when e.avg_estimate is null or t.current_estimate is null then '缺对照'
                  when t.current_estimate<>e.avg_estimate then '不一致' else '同库一致' end as comparison
      from speb_stock_eps_trends t
      left join speb_stock_earnings_estimates e on e.symbol=t.symbol and e.period=t.period and
           e.report_date=t.report_date and e.estimate_type='earnings' and e.currency=t.currency
      left join speb_stock_earnings_estimates r on r.symbol=t.symbol and r.period=t.period and
           r.report_date=t.report_date and r.estimate_type='revenue' and r.currency=t.currency
      where t.period in ('0y','+1y') and t.symbol in (select unnest(?))
      order by t.symbol,t.report_date,t.period
    """)
    xia=query("""
      select x.symbol as t,x.currency,cast(x.report_date as varchar) as endDate,
             x.estimate_avg_eps as eps,x.seven_days_ago_estimate_avg_eps as ago7,
             x.thirty_days_ago_estimate_avg_eps as ago30,x.sixty_days_ago_estimate_avg_eps as ago60,
             x.ninety_days_ago_estimate_avg_eps as ago90,r.estimate_avg_revenue as sales
      from xia_stock_earning_estimates x
      left join xia_stock_revenue_estimates r on r.symbol=x.symbol and r.report_date=x.report_date
          and r.period_type=x.period_type and r.currency=x.currency
      where x.period_type='annual' and x.symbol in (select unnest(?))
      order by x.symbol,x.report_date
    """)
    db.close()
    require(len({(r["t"],r["sourceDay"],r["period"]) for r in samples})==len(samples),
            "相对预测期存在重复")
    require(len({(r["t"],r["endDate"]) for r in xia})==len(xia),"财年存在重复")
    return dict(stats=stats,speb=samples,xia=xia,reader=duckdb.__version__)
