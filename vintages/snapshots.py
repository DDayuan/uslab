"""One dated pair per month; keep each table's own historical Dolt commit."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from tech.market import UNIVERSE
from .archive import commits,query,OUT
import re

def schedule():
    obs=defaultdict(dict)
    for item in commits():
        m=re.fullmatch(r"(eps|sales)_estimate (\d{4}-\d\d-\d\d) update",item["message"])
        if not m:continue
        key,day=m.groups()
        if not day<=item["date"][:10] or item["date"][:7]!=day[:7]:continue
        obs[day].setdefault(key,item)
    months={}
    for day in sorted(obs):
        if len(obs[day])==2:months[day[:7]]=(day,obs[day])
    return list(months.values())

def snapshot(pair):
    day,items=pair
    assert re.fullmatch(r"\d{4}-\d\d-\d\d",day)
    stated=day
    if day in ("2026-06-29","2025-04-28"):
        a,b=(items[k]["commit_hash"] for k in ("eps","sales"))
        actual=query("junetiming" if day=="2026-06-29" else "aprtiming",f"SELECT MAX(date) AS latest FROM eps_estimate AS OF '{a}' UNION ALL SELECT MAX(date) AS latest FROM sales_estimate AS OF '{b}'",a)
        if len(actual)!=2 or actual[0]!=actual[1]:raise ValueError("dates differ")
        day=actual[0]["latest"]
        if not re.fullmatch(r"\d{4}-\d\d-\d\d",day) or day[:7]!=stated[:7] or day>=stated:raise ValueError("unexpected observation date")
    symbols=",".join("'"+t+"'" for t in sorted(UNIVERSE))
    queries=[]
    for key in ["eps","sales"]:
        rev=items[key]['commit_hash']
        if not re.fullmatch("[0-9a-v]{32}",rev):raise ValueError(rev)
        queries.append(f"SELECT '{key}' AS metric,date,act_symbol,period,period_end_date,consensus,count,high,low,year_ago FROM {key}_estimate AS OF '{rev}' WHERE date='{day}' AND act_symbol IN ({symbols}) AND period IN ('Current Quarter','Next Quarter')")
    rows=query("pair-"+day," UNION ALL ".join(queries),items["eps"]["commit_hash"])
    if not rows or set(r["metric"] for r in rows)!={"eps","sales"}:raise ValueError("missing metric "+day)
    for r in rows:
        if r["date"]!=day or r["act_symbol"] not in UNIVERSE:raise ValueError("query scope")
        source=items[r['metric']]
        r.update(commit=source["commit_hash"],committed=source["date"],logDay=stated)
    return rows

def main():
    months=schedule()
    print("month ends", [day for day,_ in months],flush=True)
    if not months:raise ValueError("no commits")
    print("pilot",snapshot(months[-1])[:1],flush=True)
    def fetch(pair):
        try:print(pair[0],len(snapshot(pair)),flush=True)
        except Exception as e:print(pair[0],type(e).__name__,str(e)[:95],flush=True)
    with ThreadPoolExecutor(3) as p:list(p.map(fetch,months[:-1]))
if __name__=="__main__":main()
