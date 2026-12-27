"""R4: archive facts in observation time, not the date on the provider's page."""
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from audit import require
from feeds import digest, read
from forward import consensus
from tech.market import UNIVERSE

ET = ZoneInfo("America/New_York")
HERE = Path(__file__).resolve().parent
BATCH = re.compile(r"\d{8}T\d{6,12}")
LABELS = ["Revenue This Year","Revenue Next Year","EPS This Year","EPS Next Year"]
METRICS = ("sales","eps")


def timestamp(s):
    ts = datetime.fromisoformat(s)
    require(ts.tzinfo is not None, "缺少时区")
    return ts.astimezone(timezone.utc)


def local_day(s):
    return timestamp(s).astimezone(ET).date().isoformat()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def fiscal_ends(html, c):
    labels = {}
    for tr in re.findall(r"<tr\b.*?</tr>",html,re.S):
        row = [consensus.clean(x) for x in re.findall(r"<t[hd]\b.*?>(.*?)</t[hd]>",tr,re.S)]
        if row and row[0] in ("Fiscal Year","Period Ending"):
            require(row[0] not in labels or labels[row[0]] == row, "财年表有歧义")
            labels[row[0]] = row
    years = labels["Fiscal Year"]
    periods = labels["Period Ending"]
    ends = []
    for fy in (c["year"], c["year"]+1):
        label = f"FY {fy}E"
        require(years.count(label) == 1, "财年标题不唯一")
        ends.append(consensus.us_day(periods[years.index(label)]).isoformat())
    require(ends[0] == c["end"] and ends[0] < ends[1], "财年截止日不符")
    return ends


def summary_values(html):
    text = consensus.clean(re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S))
    require("USD" in text and "S&P Global Market Intelligence" in text, "币种或发布方不符")
    raw = []
    for label in LABELS:
        hits = re.findall(re.escape(label) + r" ([−-]?[\d.,]+[TMB]?) from", text)
        require(len(hits) <= 1, "预测摘要冲突")
        if hits:
            is_revenue = label.startswith("Revenue")
            require(is_revenue == (hits[0][-1] in "TMB"), "预测单位不符")
        raw.append(hits[0] if hits else None)
    return raw


def convert(values):
    return [None if v is None else consensus.money(v) for v in values]


def snapshot(folder, checks=HERE/"checks"):
    m = read(folder/"manifest.json")
    require(BATCH.fullmatch(folder.name) and set(m) == set(UNIVERSE), "批次名或股票池异常")
    review = checks/(folder.name + ".json")
    proof = read(review) if review.exists() else None
    if proof:
        require(proof["batch"] == folder.name and proof["fields"] == LABELS and
                set(proof["pages"]) == set(UNIVERSE), "复核批次或字段不符")
    pages = {}
    for t in sorted(m):
        meta = m[t]
        body = (folder/(t+".html")).read_bytes()
        require(meta["url"] == consensus.url(t) and meta["size"] == len(body)
                and meta["sha256"] == digest(body), t+" 来源或文件摘要不符")
        received = meta["received"]
        require(timestamp(received) <= datetime.now(timezone.utc), t+" 时间超前")
        day = local_day(received)
        html = body.decode("utf-8")
        c = consensus.parse(html,t,day)
        ends = fiscal_ends(html,c)
        raw = summary_values(html)
        vals = convert(raw)
        require(vals == [c["sales"],c["next"],c["eps"],c["nextEps"]], t+" 摘要与预测表不符")
        other = None
        if proof:
            require(proof["pages"][t]["url"] == meta["url"], "复核地址不符")
            other = proof["pages"][t]["values"]
            require(len(other) == 4, "复核字段不足")
        check = "未另核" if other is None else ("同源一致" if convert(other)==vals else "同源冲突")
        periods = [
            dict(year=c["year"]+i,end=ends[i],sales=vals[i],eps=vals[2+i],
                 epsBasis="non-GAAP" if c["adjusted"] else None,
                 coverage=c["count"] if i==0 else None)
            for i in range(2)]
        pages[t] = dict(day=day, received=received, updated=c["date"], url=meta["url"],
                        sha256=meta["sha256"], httpDate=meta.get("httpDate"), periods=periods,
                        displayed=raw, check=check, review=other)
    ready = max((x["received"] for x in pages.values()),key=timestamp)
    require(len({p["day"] for p in pages.values()}) == 1, "批次跨越纽约午夜，不能合并为同日")
    return dict(id=folder.name, ready=ready, day=local_day(ready), pages=pages,
                manifest=digest((folder/"manifest.json").read_bytes()),
                review=digest(review.read_bytes()) if proof else None,
                reviewRecordedAt=proof["recordedAt"] if proof else None)


def pin_batch(archive, item):
    """Existing captures cannot be overwritten, even if the source manifest changes."""
    path = archive/(item["id"]+".json")
    body = canonical(item)
    archive.mkdir(exist_ok=True, parents=True)
    if path.exists():
        require(body == path.read_bytes(), "已封存批次发生变化 "+item["id"])
    else:
        with path.open("xb") as f:
            f.write(body)


def collect_history(root, archive):
    captures, issues = [], []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or not BATCH.fullmatch(folder.name):
            continue
        try:
            m = read(folder/"manifest.json")
            errors = sorted(t for t,v in m.items() if "error" in v)
            if errors:
                raise ValueError(f"{len(errors)} 家抓取失败，整批不比较")
            data = snapshot(folder)
            pin_batch(archive,data)
            captures.append(data)
        except (ValueError, KeyError, OSError, IndexError, StopIteration, TypeError) as exc:
            if (archive/(folder.name+".json")).exists():
                raise ValueError("已封存原件复核失败 "+folder.name) from exc
            issues.append(dict(batch=folder.name, reason=str(exc) or "原件缺失或表格结构异常"))
    accepted = {x["id"] for x in captures}
    if archive.exists():
        require(all(p.stem in accepted for p in archive.glob("*.json")), "已封存批次缺少对应原件")
    require(captures, "没有完整的机构预期批次")
    return sorted(captures,key=lambda d:timestamp(d["ready"])), issues


def change(before, after, metric, blocked=None):
    """Use absolute change for non-positive bases. Never impute unavailable values."""
    out = dict(old=before[metric] if before else None, new=after[metric],
               delta=None, fraction=None, status=blocked)
    if blocked:
        return out
    if before is None:
        out["status"]="无同财年基线"
    elif before["end"] != after["end"] or before["year"] != after["year"]:
        out["status"]="财年或截止日不匹配"
    elif metric=="eps" and (not after["epsBasis"] or after["epsBasis"]!=before["epsBasis"]):
        out["status"]="EPS 口径待核"
    elif out["old"] is None or out["new"] is None:
        out["status"]="缺字段"
    else:
        a,b = (Decimal(str(out[key])) for key in ("old","new"))
        out.update(delta=float(b-a),fraction=float((b-a)/a) if a>0 else None,
                   status="上调" if b>a else "下调" if b<a else "未变")
    return out


def daily(captures):
    groups = defaultdict(list)
    for capture in captures:
        groups[capture["day"]].append(capture)
    result = []
    for day, group in sorted(groups.items()):
        group.sort(key=lambda b:timestamp(b["ready"]))
        pages = {}
        for t in sorted(group[0]["pages"]):
            copies = [b["pages"][t] for b in group]
            latest = max(copies, key=lambda p:timestamp(p["received"]))
            keys = {canonical([{k:v for k,v in f.items() if k!="coverage"}
                                for f in p["periods"]]) for p in copies}
            hold = None
            if len(keys)>1 or any(p["check"]=="同源冲突" for p in copies):
                hold = "同日版本冲突"
            elif latest["updated"] < max(p["updated"] for p in copies):
                hold = "来源日期回退"
            pages[t] = dict(latest, hold=hold)
        result.append(dict(day=day, ready=group[-1]["ready"], ids=[b["id"] for b in group],pages=pages))
    return result


def compare(left,right):
    require(left["day"] < right["day"], "仅支持跨日对比")
    rows=[]
    for t, page in right["pages"].items():
        previous=left["pages"][t]
        hold=page["hold"] or previous["hold"]
        if not hold and page["updated"] < previous["updated"]:
            hold="来源日期回退"
        for i,now in enumerate(page["periods"]):
            prior=next((p for p in previous["periods"] if p["year"]==now["year"]),None)
            row=dict(t=t, day=right["day"], previousDay=left["day"], nextFY=bool(i),
                     year=now["year"], end=now["end"], oldUpdated=previous["updated"],
                     updated=page["updated"], oldCoverage=prior["coverage"] if prior else None,
                     coverage=now["coverage"],url=page["url"], reviewed=page["check"])
            for k in METRICS:
                field_hold = hold
                if (not hold and prior and page["updated"] == previous["updated"] and
                    prior[k] != now[k] and prior[k] is not None and now[k] is not None):
                    field_hold = "来源同日异值"
                row[k] = change(prior,now,k,field_hold)
            rows.append(row)
    return rows


def summarize(rows):
    labels=defaultdict(list)
    by_name=defaultdict(list)
    for r in rows:
        by_name[r["t"]].extend(r[k]["status"] for k in METRICS)
    for t,states in sorted(by_name.items()):
        if any(s not in ("上调","下调","未变") for s in states):
            labels["待核"].append(t)
        elif any(s!="未变" for s in states):
            labels["有变化"].append(t)
        else:
            labels["未变"].append(t)
    return {k:labels[k] for k in ("有变化","未变","待核")}
