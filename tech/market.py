"""Tech universe and public daily feed snapshots. SPY is a reference only."""
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import uuid
import os
import time
import requests
from feeds import CACHE as BASE, now, digest, read, save, ECB, YAHOO
from sessions import completed

CACHE=BASE/"tech"
UNIVERSE={
 "AAPL":("苹果","消费硬件",320193), "MSFT":("微软","软件与云",789019),
 "AMZN":("亚马逊","互联网平台",1018724), "GOOGL":("谷歌 A","互联网平台",1652044),
 "META":("Meta","互联网平台",1326801), "ORCL":("甲骨文","软件与云",1341439),
 "CRM":("赛富时","软件与云",1108524), "ADBE":("Adobe","软件与云",796343),
 "NOW":("ServiceNow","软件与云",1373715), "INTU":("Intuit","软件与云",896878),
 "NVDA":("英伟达","芯片设计",1045810), "AVGO":("博通","芯片设计",1730168),
 "AMD":("超威半导体","芯片设计",2488), "QCOM":("高通","芯片设计",804328),
 "TXN":("德州仪器","芯片设计",97476), "INTC":("英特尔","芯片制造",50863),
 "MU":("美光","芯片制造",723125), "AMAT":("应用材料","半导体设备",6951),
 "LRCX":("泛林集团","半导体设备",707549), "KLAC":("科磊","半导体设备",319201),
 "CSCO":("思科","网络与安全",858877), "ANET":("Arista","网络与安全",1596532),
 "PANW":("派拓网络","网络与安全",1327567), "IBM":("IBM","企业服务",51143), "TSLA":("特斯拉","智能汽车与机器人",1318605)
}
def sources(day):
    start=date.fromisoformat(day)-timedelta(days=3653)
    for t in ["SPY",*UNIVERSE]:
        k="etf" if t=="SPY" else "stocks"
        yield t+".nasdaq.json",f"https://api.nasdaq.com/api/quote/{t}/historical?assetclass={k}&fromdate={start}&todate={day}&limit=5000"
        yield t+".yahoo.json",YAHOO+t+"?interval=1d&range=10y&events=div%2Csplits"
        tag="e" if t=="SPY" else "s"
        yield t+".check.json",f"https://api.stockanalysis.com/api/symbol/{tag}/{t}/history?range=5Y"
    yield "ecb.xml",ECB
    yield "fx.json",YAHOO+"CNY=X?range=1mo&interval=1d"
    for t,(_,_,cik) in UNIVERSE.items():
        yield t+".sec.json",f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"


def fetch(name,url,folder):
    ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 USLab/1.0"
    if name.endswith(".sec.json"):
        time.sleep(.8)
        ua=os.getenv("SEC_USER_AGENT","USLab/1.0 personal financial research (Python requests)")
    for n in range(3):
        try:
            res=requests.get(url,headers={"User-Agent":ua},timeout=(15,45))
            res.raise_for_status()
            if not res.url.startswith("https://") or len(res.content)<150:
                raise ValueError("响应无效")
            if name.endswith(".json"):
                obj=res.json()
                if name.endswith(".nasdaq.json") and not obj.get("data"):
                    raise ValueError("未取得历史收盘")
                if name.endswith(".yahoo.json") and not obj["chart"].get("result"):
                    raise ValueError("未取得复权数据")
            (folder/name).write_bytes(res.content)
            return dict(url=url,received=now().isoformat(),httpDate=res.headers.get("Date"),
                        sha256=digest(res.content),size=len(res.content))
        except Exception as e:
            if n==2 or getattr(getattr(e,"response",None),"status_code",0) in (403,429):
                raise
            time.sleep(2**(n+1))


def collect():
    day=completed()
    folder=CACHE/(now().strftime("%Y%m%dT%H%M%S")+"-"+uuid.uuid4().hex[:6])
    folder.mkdir(parents=True)
    m=dict(session=day,id=folder.name,started=now().isoformat(),files={},errors={})
    print(folder,flush=True)
    with ThreadPoolExecutor(3) as pool:
        jobs={pool.submit(fetch,k,u,folder):k for k,u in sources(day)}
        for job in as_completed(jobs):
            k=jobs[job]
            try:
                m["files"][k]=job.result()
            except Exception as e:
                m["errors"][k]=str(e)[:230]
            save(folder/"pending.json",m)
    m["finished"]=now().isoformat()
    save(folder/"manifest.json",m)
    print(len(m["files"]),m["errors"],flush=True)
    return folder


def verify(folder):
    m=read(folder/"manifest.json")
    if m["id"]!=folder.name: raise ValueError("批次名错误")
    expected=dict(sources(m["session"]))
    for name,entry in m["files"].items():
        if expected.get(name)!=entry["url"] or digest((folder/name).read_bytes())!=entry["sha256"]:
            raise ValueError(name+" 摘要或来源不匹配")
    if {n for n in expected if (folder/n).exists()}!=set(m["files"]):raise ValueError("来源清单不完整")
    return m

if __name__=="__main__":
    verify(collect())
