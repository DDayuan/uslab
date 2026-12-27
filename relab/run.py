"""R3. Inspect documented relationships and reproduce R2 risk diagnostics, offline."""
from collections import defaultdict
from datetime import date
from itertools import combinations
import json
from pathlib import Path
from urllib.parse import urlsplit
import numpy as np
import pandas as pd

from audit import require
from feeds import read, digest
from tech.market import UNIVERSE
from factorlab.models import frames, past, ridge, ranks, ic, partial_ic
from factorlab.data import CAPEX

HERE = Path(__file__).resolve().parent
BATCH = "20261216T002545-retry"
LAB = HERE.parent / "factorlab" / "output" / BATCH
TYPES = {"supply":"采购事实", "commitment":"采购承诺", "deployment":"技术采用",
         "plan":"预期与计划", "competition":"业务竞争", "media":"媒体共现"}
HOSTS = {"SEC":"www.sec.gov", "issuer":"nvidianews.nvidia.com",
         "media":"www.investing.com", "filing":"ir.amd.com"}


def validate(records, panel):
    require(len({r["id"] for r in records}) == len(records), "证据编号重复")
    for rec in records:
        link = urlsplit(rec["url"])
        require(link.scheme == "https" and link.hostname == HOSTS[rec["source"]], "出处不符")
        date.fromisoformat(rec["published"])
        if rec["source"] == "SEC":
            tagged = panel[(panel.t == rec["issuer"]) & (panel.accession == rec["accn"])]
            require(len(tagged) and tagged.filed.eq(rec["published"]).all() and
                    rec["accn"].replace("-","") in link.path, "10-K 日期或申报号不符")
        if rec["source"] == "media":
            require(not rec["claims"] and all(rec[k] for k in ("origin","story","event")),
                    "媒体不得升级为业务联系")
            require(set(rec["mentions"]) <= set(UNIVERSE), "未消歧公司")
        else:
            require(rec["claims"] and "mentions" not in rec, "来源类型错误")
        for c in rec["claims"]:
            require(c["kind"] in TYPES and c["kind"] != "media", "不支持的关系")
            require(c["from"] in UNIVERSE and set(c["to"]) <= set(UNIVERSE)
                    and c["from"] not in c["to"] and c["scope"] and c["description"],
                    "自环、未知公司或证据不完整")


def graph(records, day):
    """Cumulative evidence, never a representation that a contract is still in force."""
    sources = defaultdict(list)
    articles = {}
    for rec in sorted(records, key=lambda r: (r["published"], r["id"])):
        if rec["published"] >= day:
            continue
        if rec["source"] == "media":
            key = (rec["origin"], rec["story"])
            if key in articles:
                require(set(articles[key]["mentions"]) == set(rec["mentions"])
                        and articles[key]["event"] == rec["event"], "转载内容不一致，需人工核对")
            else:
                articles[key] = rec
            continue
        for c in rec["claims"]:
            for t in c["to"]:
                sources[c["from"], t, c["kind"], c["scope"]].append(rec["id"])
    events = defaultdict(set)
    for item in articles.values():
        for a, b in combinations(sorted(set(item["mentions"])), 2):
            key = (a, b, "media", "媒体样本共现")
            sources[key].append(item["id"])
            events[key].add(item["event"])
    edges = []
    for key, doc_ids in sorted(sources.items()):
        a, b, kind, scope = key
        media = kind == "media"
        edges.append(dict(a=a,b=b,kind=kind,scope=scope,docs=doc_ids,
                          stories=len(doc_ids) if media else None,
                          events=len(events[key]) if media else None))
    return edges


def decompose(panel, results):
    """Residualize BOTH ranks with identical controls. Do not re-rank residuals."""
    batch = frames(panel, 6)
    details, stats = [], []
    for obs in results.itertuples():
        current = next(f for f in batch if f.signal == obs.signal)
        prediction, lam = ridge(past(batch, current.signal), current, "ridge")
        d = panel[panel.signal.eq(obs.signal)].set_index("t").loc[current.names]
        industry = pd.get_dummies(d.group, dtype=float).to_numpy()
        controls = np.column_stack([industry, ranks(d[["beta","vol","size"]])])
        pair = ranks(np.column_stack([prediction, current.actual])) * ((len(d)-1)/2) + (len(d)+1)/2
        residual = lambda x: pair - x @ np.linalg.lstsq(x, pair, rcond=None)[0]
        within, adjusted = residual(industry), residual(controls)
        require(np.allclose(controls.T @ adjusted, 0, atol=1e-8), "回归残差与控制项不正交")
        stats_now = [ic(prediction, current.actual), partial_ic(prediction,current.actual,industry),
                     partial_ic(prediction,current.actual,controls)]
        require(np.allclose(stats_now, [obs.ic,obs.sectorIC,obs.partialIC], atol=1e-10, rtol=0)
                and np.isclose(lam,obs.penalty), "与 R2 记录不一致")
        require(np.allclose([np.corrcoef(x.T)[0,1] for x in (pair,within,adjusted)],stats_now),
                "残差复算不符")
        stats.append(dict(day=obs.signal,entry=obs.entry,exit=obs.exit,n=len(d),ic=obs.ic,
                          industry=obs.sectorIC,partial=obs.partialIC,betaGap=obs.betaGap))
        for i, (t, row) in enumerate(d.iterrows()):
            details.append(dict(day=obs.signal,t=t,sector=row.group,beta=row.beta,
                                realizedReturn=row.r6,scoreRank=pair[i,0],returnRank=pair[i,1],
                                withinScore=within[i,0],withinReturn=within[i,1],
                                adjustedScore=adjusted[i,0],adjustedReturn=adjusted[i,1]))
    return stats, details


def capex(panel):
    # A reported company-wide outflow. No inference of recipient or contract amount.
    cols = ["signal","t","filed","start","end","url","bridgeUrl","capex"]
    table = panel[cols].copy()
    table["tag"] = CAPEX
    return json.loads(table.to_json(orient="records"))


def verify_lab():
    index = read(LAB/"manifest.json")
    require(index["batch"] == BATCH, "R2 批次错误")
    for section, root in [("outputs", LAB), ("code", HERE.parent)]:
        for name, h in index[section].items():
            require(digest((root/name).read_bytes()) == h, "R2 摘要不符 " + name)
    return index


def main():
    m = verify_lab()
    panel = pd.read_csv(LAB/"panel.csv")
    models = pd.read_csv(LAB/"models.csv")
    evidence = read(HERE/"evidence.json")
    records = evidence["records"]
    validate(records, panel)
    stats, details = decompose(panel, models[(models.months==6) & (models.model=="ridge")])
    dates = sorted(panel.signal.unique())
    graphs = {day:graph(records,day) for day in dates}
    data = dict(day=m["session"],batch=BATCH,evidence=evidence,kinds=TYPES,
                graphs=graphs,companies={k:v[0] for k,v in UNIVERSE.items()},
                stats=stats,details=details,capex=capex(panel))
    out = HERE/"output"
    out.mkdir(exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
    (out/"research.json").write_bytes(payload.encode())
    template = (HERE/"template.html").read_text(encoding="utf-8")
    (out/"index.html").write_bytes(template.replace("__CONTENT__",payload).encode())
    pd.DataFrame(details).to_csv(out/"risk.csv",encoding="utf-8-sig",index=False,lineterminator="\n")
    manifest = dict(version="R3", recorded=evidence["recordedAt"],
                    R2=digest((LAB/"manifest.json").read_bytes()),
                    files={f.relative_to(HERE).as_posix():digest(f.read_bytes()) for f in (
                        HERE/"run.py",HERE/"evidence.json",HERE/"template.html",HERE/"README.md",
                        out/"index.html",out/"research.json",out/"risk.csv")})
    (out/"manifest.json").write_bytes(json.dumps(manifest,ensure_ascii=False,indent=2).encode())
    last = graphs[dates[-1]]
    print(dates[-1], len(dates), len(last), len({v[k] for v in last for k in ("a","b")}),
          len(stats), len(details), stats[-1])


if __name__ == "__main__":
    main()
