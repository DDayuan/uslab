"""Research scenarios only. Inputs are CNY market values, including current holdings."""
import math
from feeds import NAMES

ALIASES = {"GOOGL":["谷歌","谷哥","谷歌a","google","alphabet","谷歌股票"],
           "SPY":["标普","大盘","宽基","指数基金","标普500","s&p 500"],
           "AAPL":["苹果","apple"],"MSFT":["微软","microsoft"],"NVDA":["英伟达","nvidia"],
           "AMZN":["亚马逊","amazon"],"JNJ":["强生","johnson"],"JPM":["摩根大通","jpmorgan"],
           "XOM":["埃克森","美孚","exxon"]}


def resolve(query):
    import re
    s = str(query).lower().strip()
    if re.search(r"(?<![a-z])goog(?![a-z])",s) or "谷歌c" in s or "谷歌 c" in s:
        raise ValueError("当前只覆盖 Alphabet A 类 GOOGL，C 类 GOOG 需单独核验。")
    found = [t for t in NAMES if re.search(r"(?<![a-z])"+t.lower()+r"(?![a-z])",s)
             or any(x in s for x in ALIASES[t])]
    if len(found)!=1:
        raise ValueError("请一次查一个已覆盖的标的，下方列表可直接选择。资金参数请在左侧填写。")
    return found[0]


def value(x):
    v = float(x)
    if not math.isfinite(v) or v<0 or v>1e10:
        raise ValueError("请填写有效的人民币金额")
    return v


def floor_cent(x):
    return math.floor(x*100+1e-7)/100


def plan(report, request):
    focus = resolve(request.get("query","GOOGL"))
    budget = value(request.get("budget",100000))
    horizon = request.get("horizon","unknown")
    tolerance = value(request.get("risk",0))
    held = request.get("held",{})
    if horizon not in ("unknown","short","middle","long") or tolerance not in (0,5,10,15,20,30):
        raise ValueError("请选择有效期限和压力亏损预算")
    if not isinstance(held,dict) or set(held)-set(NAMES):
        raise ValueError("持仓超出覆盖范围，请仅模拟独立资金账户")
    owned = {t:value(held.get(t,0)) for t in NAMES}
    cash = budget-sum(owned.values())
    if budget <= 0 or cash<0:
        raise ValueError("预算须大于零并包含已有持仓市值")
    notes = []
    if horizon!="long":
        notes.append("资金可能在五年内使用或期限未定，暂不把它分给美股。")
    if not tolerance:
        notes.append("尚未明确可承担的亏损金额，先保留流动性。")
    usable = not notes
    # SPY falls 50%, stocks fall 70%, and USD/CNY falls 10%, simultaneously.
    stress = {t:(.55 if t=="SPY" else .73) for t in NAMES}
    risk_limit = budget*tolerance/100
    risk_used = sum(owned[t]*stress[t] for t in NAMES)
    equity = min(.8,(tolerance/100)/(.9*.55+.1*.73)) if usable else 0.
    targets = {"SPY":floor_cent(budget*equity*.9)}
    for t in report["model"]["rule"]:
        if report["assets"][t]["filing"]:
            targets[t] = floor_cent(budget*equity*.05)
        elif usable:
            notes.append(t+" 缺少近期可比 SEC 记录，相应额度留作现金。")
    over = [t for t in NAMES if owned[t]>targets.get(t,0)+.01]
    if over:
        notes.append("已有持仓超出本情景目标（"+"、".join(over)+"），暂停全部新增，先人工复核，不自动卖出。")
    if risk_used>risk_limit and tolerance:
        notes.append("现有持仓的压力亏损已超过预算。")
    blocked = not usable or bool(over) or risk_used>risk_limit
    result = {}
    for t in NAMES:
        target = targets.get(t,0)
        gap = 0 if blocked else floor_cent(max(0,target-owned[t]))
        first = floor_cent(gap/3)
        price = report["assets"][t]["close"]*report["fx"]["rate"]*1.0015
        result[t] = {"held":owned[t], "target":target, "gap":gap, "first":first,
                     "whole":math.floor(first/price), "stress":stress[t]*(owned[t]+gap)}
    total = sum(x["gap"] for x in result.values())
    remaining = round(cash-total,2)
    return {"ticker":focus, "lines":result, "cash":remaining, "available":cash, "budget":budget,
            "blocked":blocked, "reasons":notes, "add":round(total,2),
            "first":round(sum(x["first"] for x in result.values()),2),
            "stress":round(sum(x["stress"] for x in result.values()),2), "limit":risk_limit}
