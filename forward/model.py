"""F2. Report source fields and arithmetic identities only, in USD billions.
Executable policy: never interpret missing decisions as zero or inject an estimate.
"""
from math import isfinite
from feeds import ROOT,read
from forward.actuals import FOURTH_QUARTER

VERSION="F2"
HERE=ROOT/"forward"
REVIEWED=read(HERE/"inputs"/"reviewed.json")
GUIDES={t:v for family in ("chips","software","platforms")
        for t,v in read(HERE/"inputs"/(family+".json")).items()}
USER_GOAL={"currency":"USD","drawdown":.20}
# Every downstream consumer must distinguish unavailable from a 0% position.
DECISIONS=("fairValue","score","rank","entry","allocation","qualified","annualReturn")
FIELDS={"t","name","industry","quote","quoteSource","guide","actual","cons",
        "guidanceCheck","span","bridge","years","nextGrowth","historyCagr","decisions"}

def guidance(t,c,f,day):
    g=GUIDES[t]
    if g["published"]>day:
        raise ValueError(t+" 指引晚于报告日")
    if f["filingEnd"]!=REVIEWED[t] or c["year"]!=g["referenceFY"] or day>c["end"]:
        return "披露期变化，待重核",None,None
    if g.get("reviewOn") and day>=g["reviewOn"]:
        return "到财报复核日，待重核",None,None
    check="与已核对财报期一致，期中更新需另查"
    if g.get("salesYear"):
        return check,[g["salesLow"],g["salesHigh"]],"公司全年营收指引"
    if t in FOURTH_QUARTER and g.get("salesQuarter") and f.get("nineMonths") is not None:
        return check,[f["nineMonths"]+g[k] for k in ("salesLow","salesHigh")],"申报前九月营收加第四季指引，非公司全年指引"
    return check,None,"无可比全年区间，不把部分季度或分部指引年化"

def forecast(t,a,c,f,day):
    if not (isfinite(a["close"]) and a["close"]>0 and f["sharesDate"]<=day and c["date"]<=day):
        raise ValueError("报价或时点异常 "+t)
    check,span,note=guidance(t,c,f,day)
    if c["sales"]<=0 or c["next"] is not None and (not isfinite(c["next"]) or c["next"]<=0):
        raise ValueError(t+" 营收来源异常")
    history=c["history"]
    # Forecasts are individual observations. Never fill from an adjacent year.
    return dict(t=t,name=a["name"],industry=a["group"],quote=a["close"],
                quoteSource="Yahoo + Stock Analysis" if a["nasdaq"] is None else "Yahoo + Nasdaq",
                guide=GUIDES[t],actual=f,cons=c,guidanceCheck=check,span=span,bridge=note,
                years=[dict(fy=c["year"],sales=c["sales"],op=c["op"],net=c["net"],fcf=c["fcf"],eps=c["eps"]),
                       dict(fy=c["year"]+1,sales=c["next"],op=None,net=None,fcf=None,eps=c["nextEps"]),
                       dict(fy=c["year"]+2,sales=None,op=None,net=None,fcf=None,eps=None)],
                nextGrowth=None if c["next"] is None else c["next"]/c["sales"]-1,
                historyCagr=(history[-1]/history[0])**(1/(len(history)-1))-1,
                decisions=dict.fromkeys(DECISIONS))

def verify_row(r,source,day):
    """Second, separate check against parsed source, invoked before every publication."""
    t=r["t"]
    if set(r)-{"sources"}!=FIELDS or r["decisions"]!=dict.fromkeys(DECISIONS):
        raise ValueError(t+" 未批准的决策或输出字段")
    c=r["cons"]
    if c!=source or r["guide"]!=GUIDES[t]:
        raise ValueError(t+" 来源或预测被改写")
    base,nxt=source["sales"],source["next"]
    if r["nextGrowth"]!=(None if nxt is None else nxt/base-1):
        raise ValueError(t+" 增速未直通")
    one,two,three=r["years"]
    if [x["fy"] for x in r["years"]]!=list(range(c["year"],c["year"]+3)):
        raise ValueError(t+" 财年错配")
    if one!={k:source[k] for k in ("sales","op","net","fcf","eps")}|{"fy":source["year"]}:
        raise ValueError(t+" 当年预期不一致")
    if two["sales"]!=nxt or two["eps"]!=source["nextEps"]:
        raise ValueError(t+" 次年来源不一致")
    for p in (two,three):
        if set(p)!=set(one) or any(p[k] is not None for k in (("op","net","fcf") if p is two else ("sales","op","net","fcf","eps"))):
            raise ValueError(t+" 不得推填未获取字段")
    if (r["guidanceCheck"],r["span"],r["bridge"])!=guidance(t,c,r["actual"],day):
        raise ValueError(t+" 指引口径不一致")
    return True
