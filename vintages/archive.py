"""Read-only dated public snapshots. No inference of publication from a row date."""
import json,re,hashlib,time
from pathlib import Path
import requests
from sources_lab.public import ROOT,audit_file,stamp
BASE="https://www.dolthub.com/api/v1alpha1/post-no-preference/earnings/"
D=ROOT/"candidateA"/"dolt"
HERE=Path(__file__).resolve().parent
OUT=HERE/"output"
LAST="2026-12-20"
HEAD="tpmjiefqu74fsatdtupu71mtmkps90tj"

def query(name,q,rev):
    if not re.fullmatch("[a-v0-9]{32}",rev):raise ValueError("bad revision")
    D.mkdir(parents=True,exist_ok=True)
    f=D/(name+".json")
    url=BASE+"master"
    if name!="log" and "AS OF '"+rev+"'" not in q:raise ValueError("revision not pinned")
    if f.exists():
        m=audit_file(f)
        if m['url']!=url or m['q']!=q:raise ValueError('query changed')
        a=json.loads(f.read_bytes())
    else:
        r=requests.get(url,params={"q":q},timeout=(12,115))
        r.raise_for_status()
        a=r.json()
        if a.get('query_execution_status')!='Success':raise ValueError(a.get('query_execution_message','query failed')[:140])
        if a.get("commit_ref")!="master" or a.get("sql_query")!=q:raise ValueError("unexpected revision/query")
        f.write_bytes(r.content)
        meta=dict(url=url,q=q,received=stamp(),httpDate=r.headers.get("Date"),size=len(r.content),sha256=hashlib.sha256(r.content).hexdigest())
        f.with_suffix(".json.receipt").write_text(json.dumps(meta,indent=2),encoding="utf8")
    if a.get("commit_ref")!="master" or a.get("sql_query")!=q:raise ValueError("unexpected revision/query")
    return a['rows']

def commits():
    rows=query("log","SELECT commit_hash,date,message FROM dolt_log LIMIT 500",HEAD)
    start=next(i for i,r in enumerate(rows) if r["commit_hash"]==HEAD)
    rows=rows[start:]
    for offset in (495,990):
        f=D/("history"+str(offset)+".json")
        info=audit_file(f)
        a=json.loads(f.read_bytes())
        if (a["sql_query"]!=f"SELECT commit_hash,date,message FROM dolt_log LIMIT 500 OFFSET {offset}" or
            not info["url"].startswith(BASE+"master?") or a["commit_ref"]!="master"):
            raise ValueError("log page mismatch")
        page=a["rows"]
        if page[:5]!=rows[-5:]:raise ValueError("discontinuous history")
        rows.extend(page[5:])
    return rows

if __name__=="__main__":
    v=commits()
    print(len(v),v[:2],v[-2:],flush=True)
