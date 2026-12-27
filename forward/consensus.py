"""Only public, rendered Stock Analysis forecast table cells, no subscription fields."""
import re
from datetime import datetime,date
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from time import sleep
from feeds import save,read,digest,now,CACHE
from tech.market import fetch,UNIVERSE

def url(t):
    return "https://stockanalysis.com/stocks/"+t.lower()+"/forecast/"

def clean(s):
    return " ".join(unescape(re.sub("<[^>]+>"," ",s)).split())

def money(s):
    if s in ("-","N/A","—"):return None
    x=re.fullmatch(r"(-?[\d.]+)([TMB]?)",s.replace(",","").replace("−","-"))
    if not x:raise ValueError("未知金额单位 "+s)
    return float(x[1])*{"B":1,"T":1000,"M":.001,"":1}[x[2]]

def us_day(s):
    return datetime.strptime(s,"%b %d, %Y").date()

def parse(html,t,day):
    title=re.search(r"<title>(.*?)</title>",html)
    if not title or "("+t+")" not in title[1]:raise ValueError("预期标的不匹配 "+t)
    text=clean(re.sub(r"<(script|style)\b.*?</\1>"," ",html,flags=re.S))
    source=re.search(r"Data Sources: S&P Global.*?Last updated: (\w+ \d+, \d{4})",text)
    if not source:raise ValueError(t+" 缺少来源日期")
    at=us_day(source[1])
    asof=date.fromisoformat(day)
    if at>asof:raise ValueError(t+" 一致预期超前")
    tbl={}
    for tr in re.findall(r"<tr\b.*?</tr>",html,re.S):
        row=[clean(c) for c in re.findall(r"<t[hd]\b.*?>(.*?)</t[hd]>",tr,re.S)]
        if len(row)>=7:tbl.setdefault(row[0],row)
    i=next(j for j,h in enumerate(tbl["Fiscal Year"]) if re.fullmatch(r"FY \d{4}E",h))
    end=us_day(tbl["Period Ending"][i])
    fy=int(tbl["Fiscal Year"][i][3:7])
    if tbl["Fiscal Year"][i+1]!="FY "+str(fy+1)+"E" or end<=us_day(tbl["Period Ending"][i-1]):
        raise ValueError(t+" 财年错位")
    def series(k,n):
        return [money(v) for v in tbl[k][i-n:i+1]]
    sales=series("Revenue",4)
    op=series("Operating Income",3)
    def summary(k,required=True):
        pat=re.escape(k)+r" (-?[\d,.]+[BMT]?) from"
        match=re.search(pat,text)
        if not match:
            if not required:return None
            raise ValueError(t+" 缺少 "+k)
        return money(match[1])
    if not all(v and v>0 for v in sales) or summary("Revenue This Year")!=sales[-1]:
        raise ValueError(t+" 收入表不一致")
    next_sales=summary("Revenue Next Year",False)
    # No numeric bounds on revenue growth. A missing field remains missing.
    next_eps=summary("EPS Next Year",False)
    match=re.search(r"Target Low Average Median High Price"+r" \$([\d.,]+)"*4+r" Change",text)
    coverage=re.search(r"According to (\d+) analysts polled by S&P Global",text)
    targets=None
    if match and coverage and "1-year stock price forecast" in text:
        low,avg,median,high=(money(x) for x in match.groups())
        if not (0<low<=avg<=high and low<=median<=high):
            raise ValueError(t+" 机构目标价上下界不一致")
        targets=dict(low=low,average=avg,median=median,high=high,count=int(coverage[1]))
    return dict(date=at.isoformat(),year=fy,end=end.isoformat(),nextEps=next_eps,targets=targets,
                adjusted="EPS and Forward PE are based on non-GAAP" in text,
                sales=sales[-1],next=next_sales,net=series("Net Income",0)[0],
                op=op[-1],fcf=series("Free Cash Flow",0)[0],eps=series("EPS",0)[0],
                count=int(tbl["No. Analysts"][i]),prior=sales[-2],history=sales[:-1],
                url=url(t))

def collect():
    folder=CACHE/"consensus"/now().strftime("%Y%m%dT%H%M%S%f")
    folder.mkdir(parents=True)
    def grab(t):
        sleep(.75)
        try:return t,fetch(t+".html",url(t),folder)
        except Exception as e:return t,{"error":str(e)[:150]}
    m={}
    with ThreadPoolExecutor(2) as pool:
        for t,x in pool.map(grab,UNIVERSE):
            m[t]=x
            save(folder/"manifest.json",m)
    return folder

def load(folder,day):
    m=read(folder/"manifest.json")
    out={}
    for t in UNIVERSE:
        raw=(folder/(t+".html")).read_bytes()
        if m[t].get("url")!=url(t) or m[t].get("sha256")!=digest(raw):
            raise ValueError(t+" 预期来源或摘要核验失败")
        out[t]=parse(raw.decode("utf8"),t,day)
        out[t].update(sha256=m[t]["sha256"],received=m[t]["received"])
    return out
