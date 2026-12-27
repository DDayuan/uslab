"""Public archive for the independent Phase A report. Does not publish to F2."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from time import sleep
from feeds import CACHE, YAHOO, now, read, save, digest
from tech.market import fetch, UNIVERSE
from forward.consensus import url
from sessions import completed
from audit import require

ROOT=CACHE/"fundamentals"
EXTRA={
    "NFLX":("奈飞","互联网平台",1065280), "ADSK":("欧特克","软件与云",769397),
    "CRWD":("CrowdStrike","网络与安全",1535527), "SNOW":("Snowflake","软件与云",1640147),
    "DDOG":("Datadog","软件与云",1561550), "DELL":("戴尔","消费硬件",1571996),
    "HPQ":("惠普","消费硬件",47217), "WDAY":("Workday","软件与云",1327811),
}
ALL={**UNIVERSE,**EXTRA}
def sources():
    for t in ["SPY",*ALL]:
        yield t+".yahoo.json",YAHOO+t+"?interval=1d&range=10y&events=div%2Csplits"
        yield t+".check.json",f"https://api.stockanalysis.com/api/symbol/{'e' if t=='SPY' else 's'}/{t}/history?range=5Y"
        if t!="SPY":
            yield t+".sec.json",f"https://data.sec.gov/api/xbrl/companyfacts/CIK{ALL[t][2]:010d}.json"
        if t in UNIVERSE:
            yield t+".html",url(t)

def collect():
    day=completed()
    folder=ROOT/now().strftime("%Y%m%dT%H%M%S%f")
    folder.mkdir(parents=True)
    m=dict(id=folder.name,session=day,started=now().isoformat(),files={},errors={})
    print(folder,flush=True)
    def task(name,link):
        if name.endswith(".html"):sleep(1)
        return fetch(name,link,folder)
    with ThreadPoolExecutor(4) as pool:
        jobs={pool.submit(task,n,u):n for n,u in sources()}
        for job in as_completed(jobs):
            n=jobs[job]
            try:m["files"][n]=job.result()
            except Exception as exc:m["errors"][n]=str(exc)[:180]
            save(folder/"pending.json",m)
    require(completed()==day,"采集中发生跨收盘变化")
    m["finished"]=now().isoformat()
    save(folder/"manifest.json",m)
    print(len(m["files"]),m["errors"],flush=True)
    return folder

def verify(folder):
    m=read(folder/"manifest.json")
    expected=dict(sources())
    require(folder.resolve().parent==ROOT.resolve() and m["id"]==folder.name,"批次路径错误")
    require(set(m["files"])|set(m["errors"])==set(expected) and not set(m["files"])&set(m["errors"]),"来源清单不全")
    for n,v in m["files"].items():
        require(v["url"]==expected[n] and digest((folder/n).read_bytes())==v["sha256"],"来源或摘要不符 "+n)
    return m

if __name__=="__main__":
    collect()
