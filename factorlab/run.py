"""Generate research artifacts. No server, cloud, brokerage or live entry point."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from audit import require
from cashroa.replay import CUT
from feeds import digest
from tech.market import CACHE
from .data import build, HORIZONS, FACTORS, EXTRA
from .models import evaluate, MODELS, ic, ranks

HERE = Path(__file__).resolve().parent
ALL = {**FACTORS, **EXTRA}


def diagnostic(x, y):
    r = ranks(x).ravel()
    # Midpoints of empirical rank intervals. Ties remain intact.
    bins = np.floor((r * (len(x)-1) + len(x)) * 5 / (2 * len(x))).astype(int)
    relative = y - y.mean()
    means = {f"q{i+1}": relative[bins == i].mean() if (bins == i).any() else np.nan
             for i in range(5)}
    return dict(n=len(x), ic=ic(x, y), tailsIC=ic(abs(r), y), **means)


def univariate(panel):
    rows = []
    for h in HORIZONS:
        for day, d in panel.loc[panel[f"exit{h}"].notna()].groupby("signal"):
            for name in ALL:
                use = d.loc[d[name].notna()]
                if len(use) < 2:
                    continue
                rows.append(dict(months=h, signal=day, entry=d.trade.iloc[0],
                                 exit=d[f"exit{h}"].iloc[0], factor=name,
                                 **diagnostic(use[name].to_numpy(), use[f"r{h}"].to_numpy())))
    return pd.DataFrame(rows)


def nonoverlap(group):
    last, count = "", 0
    for row in group.sort_values("entry").itertuples():
        if row.entry >= last:
            count += 1
            last = row.exit
    return count


def summary(panel, uni, per_seed):
    factors, models = [], []
    for (h, key), g in uni.groupby(["months", "factor"], sort=False):
        late = g[g.entry > CUT]
        kind, definition = ALL[key]
        factors.append(dict(months=h, factor=key, category=kind, formula=definition,
                            joint=key in FACTORS, coverage=int(panel[key].count()), periods=len(g),
                            minN=g.n.min(), maxN=g.n.max(), start=g.entry.min(), end=g.exit.max(),
                            ic=g.ic.mean(), tailsIC=g.tailsIC.mean(), positive=(g.ic>0).sum(),
                            lateIC=late.ic.mean(), latePeriods=len(late),
                            **{f"q{i}": g[f"q{i}"].mean() for i in range(1, 6)}))
    for (h, key), v in per_seed.groupby(["months", "model"], sort=False):
        g = v.groupby(["entry", "exit"], as_index=False).mean(numeric_only=True)
        seeds = v.groupby("seed", dropna=False).ic.mean()
        models.append(dict(months=h, model=key, title=MODELS[key], periods=len(g),
                           distinct=nonoverlap(g), minN=int(g.n.min()), maxN=int(g.n.max()),
                           start=g.entry.min(), end=g.exit.max(), ic=g.ic.mean(),
                           icMin=seeds.min(), icMax=seeds.max(), positive=(g.ic>0).sum(),
                           mse=g.mse.mean(), zeroMSE=g.zeroMSE.mean(),
                           sectorIC=g.sectorIC.mean(), partialIC=g.partialIC.mean(),
                           betaGap=g.betaGap.mean(), minDim=int(g.residualDim.min()),
                           poolGap=g.poolGap.mean(), spyGap=g.spyGap.mean()))
    return pd.DataFrame(factors), pd.DataFrame(models)


def report(m, panel, n, fac, models):
    lines = [
        "# R2 · 25 家科技公司多因子实验",
        "",
        f"核验至美东 {m['session']}。行情批次 {m['id']}，25 家与 SPY 共同 {n} 个交易日。"
        f"{panel.signal.nunique()} 次月末观察，{len(panel)} 条公司月记录，对应 {panel.accession.nunique()} 份当期申报。"
        f"11 项模型输入同时可用 {panel.common.sum()} 条，含一年回看预热期在内共 {len(panel)-panel.common.sum()} 条未入模。",
        "",
        "本页是历史研究，不提供任何当期名单、价格、仓位或交易时点。用户设定的 20% 账户回撤目标没有在本实验中验证。"
        "机构预期修正因缺少跨日、同财年历史而为空，股价涨跌未用作替代。",
        "",
        "## 同一批股票上的滚动预测",
        "",
        "每月只用出场已完成的旧样本重训。预测当月公司间未来收益的相对名次。Rank IC 越正，排序越接近实际。"
        "均方误差越小越好，零预测指所有股票都给中间秩。前五差是前五名等权相对同月可用池或 SPY 的持有期毛收益差，单位为百分点。"
        "每个种子先单独检验，再平均指标。网络之间没有按收益择优。训练截止日、每月误差、种子和正则强度见 [明细](models.csv)。",
    ]
    for h in (6, 1):
        sub = models[models.months == h]
        a = sub.iloc[0]
        lines.extend(["", f"### {h} 个月 · {a.start} 至 {a.end}", "",
                      f"{a.periods} 个滚动起点，最多仅 {a.distinct} 段互不重叠。每月 {a.minN}–{a.maxN} 家。"
                      f"零预测均方误差 {a.zeroMSE:.4f}。", "",
                      "|模型|平均 Rank IC|种子最小至最大|正 IC 期数|均方误差|前五差 vs 池|前五差 vs SPY|",
                      "|---|---:|---:|---:|---:|---:|---:|"])
        for r in sub.itertuples():
            rng = f"{r.icMin:+.3f} 至 {r.icMax:+.3f}" if r.model in ["mlp","gnn","shuffle"] else "—"
            lines.append(f"|{r.title}|{r.ic:+.4f}|{rng}|{r.positive}/{r.periods}|{r.mse:.4f}|"
                         f"{r.poolGap*100:+.2f}|{r.spyGap*100:+.2f}|")
        lines.extend(["", "看到初步结果后追加风险诊断。用行业、SPY beta、日波动和规模解释模型名次及实际收益名次，"
                      f"比较剩余部分的相关性。截面最少仅剩 {a.minDim} 个残差维度。末列为前五相对可用池的平均 beta 差。",
                      "", "|模型|原始 IC|控制行业|再控制 beta、波动及规模|前五 beta 差|",
                      "|---|---:|---:|---:|---:|"])
        for r in sub.itertuples():
            lines.append(f"|{r.title}|{r.ic:+.4f}|{r.sectorIC:+.4f}|{r.partialIC:+.4f}|{r.betaGap:+.3f}|")
    lines.extend(["", "## 单因子检验", "",
                  "用每项所有可用记录，各列为每月 Rank IC 的时间平均，覆盖范围不同。"
                  "两端 IC 用离中间名次的绝对距离检验，两头好时倾向为正，中段好时倾向为负。"
                  "单因子表含早期数据，不能与上方同池同区间结果直接相减。"
                  "[低到高五分组、后段 IC 与样本数](factors-summary.csv) · [逐月明细](factors.csv)", "",
                  "|类别|输入|定义|覆盖行|1 个月|3 个月|6 个月|12 个月|6 个月两端 IC|",
                  "|---|---|---|---:|---:|---:|---:|---:|---:|"])
    for name, (cat, desc) in ALL.items():
        sub = fac[fac.factor == name].set_index("months")
        vals = "|".join(f"{sub.at[h,'ic']:+.3f}" for h in HORIZONS)
        lines.append(f"|{cat}|{'入模' if name in FACTORS else '单测'}|{desc}|{panel[name].count()}|{vals}|"
                     f"{sub.at[6,'tailsIC']:+.3f}|")
    lines.extend(["", "## 核对与限制", "",
                  "- TTM 为滚动 12 个月。财报按申报编号配对，已披露的完整年度加当年累计减可比累计，"
                  "或直接取完整 12 个月。同比使用一年前月末可见的报表，可能与本期相隔多于或少于四个季度。营收标签不同则不算增长。",
                  "- 稀释市值仅为股价乘以最近 10-Q 季度或 10-K 全年加权平均稀释股数，再处理拆股。"
                  "它与当日实际市值存在误差。拆股恰在报告期末和提交日之间时舍弃该项。"
                  "自由现金流只扣同标签购建固定资产现金支出，未覆盖所有资本开支口径。",
                  "- 图中边来自项目静态细分行业。图网络学习自身和同行均值的不同权重。单独一家的行业收不到消息。"
                  "打乱同行对照保留全池分组规模，逐月缺失仍会改变可用邻居数。没有供应链边，也未使用商业 Barra 模型。",
                  "- 已经在前轮研究中看过这段行情。今天选出的公司可能无法代表历史股票池。"
                  "重叠收益、同一财报多次使用、交易成本和多重检验均限制结论，不能将各月超额相加或直接年化。",
                  "- [实验规则](../../PROTOCOL.md) · [逐条因子与 SEC 链接](panel.csv) · [数据与代码摘要](manifest.json) · [模型汇总](models-summary.csv)"])
    return "\n".join(lines) + "\n"


def interactive(m, panel, factors, models):
    stocks = {}
    for t, d in panel.groupby("t"):
        last = d.iloc[-1]
        stocks[t] = dict(all=len(d)-12, covered=int(d.common.sum()), last=last.signal,
                         missing=[v[1] for k, v in FACTORS.items() if pd.isna(last[k])])
    info = dict(day=m["session"], stocks=stocks, factors=factors.to_dict("records"),
                models=models.to_dict("records"))
    payload = json.dumps(info, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    return (HERE/"template.html").read_text(encoding="utf-8").replace("__DATA__", payload)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--batch", required=True)
    args = p.parse_args()
    folder = CACHE / args.batch
    require(folder.resolve().parent == CACHE.resolve() and folder.name == args.batch, "批次路径错误")
    m, panel, n = build(folder)
    uni = univariate(panel)
    pred = pd.concat([evaluate(panel, h) for h in (6, 1)], ignore_index=True)
    fac, models = summary(panel, uni, pred)
    out = HERE / "output" / m["id"]
    out.mkdir(parents=True, exist_ok=True)
    items = {"panel": panel, "factors": uni, "models": pred,
             "factors-summary": fac, "models-summary": models}
    for name, table in items.items():
        table.to_csv(out / (name + ".csv"), index=False, encoding="utf-8-sig", lineterminator="\n")
    (out/"report.md").write_bytes(report(m, panel, n, fac, models).encode())
    (out/"index.html").write_bytes(interactive(m, panel, fac, models).encode())
    code = [*sorted(HERE.glob("*.py")), HERE/"PROTOCOL.md", HERE/"template.html"]
    code.extend(HERE.parent / name for name in ["audit.py","sessions.py","feeds.py",
                "tech/market.py","tech/facts.py","cashroa/replay.py","cashroa/filings.py"])
    artifacts = [out/(s + ".csv") for s in items] + [out/"report.md", out/"index.html"]
    record = dict(version="R2", batch=m["id"], session=m["session"], sources=m["files"],
                  manifest=digest((folder/"manifest.json").read_bytes()),
                  code={f.relative_to(HERE.parent).as_posix(): digest(f.read_bytes()) for f in code},
                  outputs={f.name: digest(f.read_bytes()) for f in artifacts})
    (out/"manifest.json").write_bytes(json.dumps(record, ensure_ascii=False, indent=2).encode())
    print(out, flush=True)
    print(models.to_string(index=False))


if __name__ == "__main__":
    main()
