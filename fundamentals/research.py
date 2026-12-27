"""Build narrative files AFTER the historical calculations. No return labels used here."""
from pathlib import Path
import pandas as pd
from audit import require
from feeds import read,digest
from forward.actuals import actuals
from forward.consensus import parse
from forward.model import GUIDES,guidance
from revisions.ledger import local_day,summary_values,convert,fiscal_ends
from .collect import UNIVERSE,ALL

HERE=Path(__file__).resolve().parent
TRENDS=HERE.parent/"sources_lab"/"output"
MU_NOTE=dict(url="https://investors.micron.com/news/press-release/2026/Micron-Technology-Inc--Reports-Record-Results-for-the-First-Quarter-of-Fiscal-2027/default.aspx",
             published="2026-12-17",period="FY2027 第二季度",
             guide="上一季度实际营收 636.1 亿美元。第二季度指引为 680 亿美元，上下浮动 15 亿美元。该公告单列，未改写 SEC 历史指标。",
             sourceType="人工核对官网公告，未封存网页全文",reviewDate="2026-12-18")
def revision_data():
    m=read(TRENDS/"manifest.json")
    f=TRENDS/"trends.csv"
    require(m["outputs"]["trends.csv"]==digest(f.read_bytes()),"R5 表摘要异常")
    trends=pd.read_csv(f,dtype={"end":str})
    for row in trends.itertuples():
        v=m["inputs"][f"gng-20261217/{row.t}.html"]
        require(row.sha256==v["sha256"] and row.url==v["url"] and row.collected==v["received"],"R5 预期来源不符")
    require(not trends.duplicated(["t","end"]).any(),"R5 多版本")
    return trends

def market_view(t,folder,m,record,trends):
    fname=t+".html"
    obs=m["files"][fname]
    day=local_day(obs["received"])
    html=(folder/fname).read_text("utf8")
    c=parse(html,t,day)
    require(convert(summary_values(html))==[c["sales"],c["next"],c["eps"],c["nextEps"]],t+" 机构原文冲突")
    c["ends"]=fiscal_ends(html,c)
    c.update(received=obs["received"],sha256=obs["sha256"])
    g=GUIDES[t]
    f=actuals(folder,t,m["session"])
    check,span,bridge=guidance(t,c,f,day)
    if f["filingEnd"]!=record.get("end"):check,span,bridge="存在更新申报，待核对",None,None
    news=None
    if t=="MU" and day>=MU_NOTE["reviewDate"]:
        news=MU_NOTE
    notes=[]
    if t=="MU" and record.get("end","")<"2026-12-03":notes.append("新业绩已公布，当前申报指标还在上个财年，需复核。")
    if t=="ADBE" and record.get("end","")<"2026-11-01":notes.append("全年业绩公告比表内季报新，不能按上季增速外推。")
    if t=="AMAT":notes.append("12 月 17 日跨路径预期核对有冲突，原值仅供复核。")
    if c["date"]>m["session"]:notes.append("预期页面更新晚于价格日。")
    valid=str(record.get("form","")).startswith("10-Q") and 0<(pd.Timestamp(c["end"])-pd.Timestamp(record["end"])).days<350
    baseline=record.get("sales")/1e9 if valid and pd.notna(record.get("sales")) else None
    recent=trends[(trends.t==t)&(trends.end==c["end"])]
    return dict(cons=c,guide=g,check=check,span=span,bridge=bridge,bulletin=news,notes=notes,
                rawGrowth=c["next"]/c["sales"]-1 if c["next"] is not None else None,
                trend=recent.iloc[0].to_dict() if len(recent) else None,seasonal=baseline,
                difference=baseline/c["sales"]-1 if baseline is not None else None)

def companies(folder,m,past,cur,ranks,wide):
    theses=read(HERE/"theses.json")
    require(set(theses)==set(UNIVERSE),"业务复核清单不全")
    trends=revision_data()
    core=cur[cur.t.isin(UNIVERSE)]
    output=[]
    for x in cur.to_dict("records"):
        t=x["t"]
        history=past[(past.t==t)&(past.value>0)]
        multiple=1/history.value
        reference=None
        if x["value"]>0 and len(history):
            quartiles=multiple.quantile([.25,.50,.75]).tolist()
            reference=dict(count=len(history),start=min(history.signal),end=max(history.signal),
                           multiples=quartiles,prices=[a*x["cfo"]/x["splitShares"] for a in quartiles],
                           percentile=(multiple<=1/x["value"]).mean())
        group=core[(core.group==x["group"])&(core.t!=t)].value.dropna()
        enriched=dict(x,name=ALL[t][0],industry=ALL[t][1],core=t in UNIVERSE,history=reference,
                      peers=len(group),peerMedian=group.median() if len(group) else None,
                      wide=next((1+i for i,v in enumerate(wide) if v["t"]==t),None))
        if t in UNIVERSE:
            enriched.update(market_view(t,folder,m,x,trends))
            enriched.update(business=theses[t][0],failure=theses[t][1])
            for i,row in enumerate(ranks):
                if row["t"]==t:
                    enriched.update(position=i+1,ranks=row["ranks"])
        output.append(enriched)
    return sorted(output,key=lambda a:(not a["core"],a.get("position",999),a.get("wide") or 999))
