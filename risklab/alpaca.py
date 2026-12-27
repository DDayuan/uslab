"""SIP data only, no order endpoints. Never persist key material or raw error bodies."""
from getpass import getpass
import os,sys
import pandas as pd
import requests
from audit import require
from feeds import CACHE,now,digest,save
from sessions import calendar

URL="https://data.alpaca.markets/v2/stocks/bars"

def keys(prompt=False):
    a,b=(os.environ.get(k) for k in ("APCA_API_KEY_ID","APCA_API_SECRET_KEY"))
    if not (a or b) and prompt:
        require(sys.stdin.isatty(),"请在本机交互式终端输入 Paper API 密钥")
        a=getpass("Alpaca Paper API key ID (hidden): ")
        b=getpass("Alpaca Paper API secret (hidden): ")
    if not a and not b and not prompt:return None
    require(bool(a and b) and all(x.isascii() and x.isalnum() for x in (a,b)),
            "需要完整的 Alpaca API Key ID 和 Secret Key，请勿使用登录名或密码")
    return a,b

def fetch(session,auth,ix,tickers,path):
    stamp=calendar().session_close(ix[-1])
    require(pd.Timestamp(now())>=stamp+pd.Timedelta(minutes=15),"SIP 免费历史查询需要等待收盘至少 15 分钟")
    params=dict(symbols=",".join(sorted(tickers)),feed="sip",timeframe="1Day",adjustment="split",
                start=ix[0].date().isoformat(),end=stamp.isoformat(),limit=10000,sort="asc")
    headers={"APCA-API-KEY-ID":auth[0],"APCA-API-SECRET-KEY":auth[1]}
    audit=dict(endpoint=URL,query=dict(params),pages=[])
    result={t:[] for t in tickers}
    used=set()
    while True:
        try:
            r=session.get(URL,params=params,headers=headers,timeout=35,allow_redirects=False)
        except requests.RequestException:
            raise ValueError("Alpaca 连接失败，暂停该来源") from None
        require(r.status_code==200,f"Alpaca HTTP {r.status_code}，暂停该来源")
        payload=r.json()
        require(isinstance(payload.get("bars"),dict) and set(payload["bars"])<=set(tickers),"Alpaca 标的异常")
        for t,rows in payload["bars"].items():result[t].extend(rows)
        # Store only public bar fields. No request headers, session or credentials.
        filename=f"bars-{len(used)}.json"
        save(path/filename,payload["bars"])
        audit["pages"].append(dict(file=filename,received=now().isoformat(),sha256=digest((path/filename).read_bytes())))
        token=payload.get("next_page_token")
        if token is None:break
        require(isinstance(token,str) and token and token not in used,"Alpaca 重复游标")
        used.add(token)
        params["page_token"]=token
    save(path/"manifest.json",audit)
    return result

def crosscheck(bars,reference):
    issues=[]
    for t in reference:
        rows=bars[t]
        days=[str(pd.Timestamp(r["t"]).tz_convert("America/New_York").date()) for r in rows]
        require(len(days)==len(set(days)),f"{t} SIP 日期重复")
        lookup=dict(zip(days,rows))
        require(set(days)==set(reference.index.strftime("%Y-%m-%d")),f"{t} SIP 交易日不一致")
        for day,row in lookup.items():
            a=float(row["c"])
            b=float(reference.at[pd.Timestamp(day),t])
            require(0<float(row["l"])<=a<=float(row["h"]) and row["v"]>0,f"{t} SIP 价格异常")
            if abs(a/b-1)>.001 or (day==str(reference.index[-1].date()) and abs(a-b)>.011):
                issues.append(dict(t=t,date=day,sip=a,yahoo=b))
    return issues

def confirm(reference,prompt=False):
    auth=keys(prompt)
    if auth is None:return dict(status="未连接，未用于研究")
    path=CACHE/"risklab_alpaca"/now().strftime("%Y%m%dT%H%M%S%f")
    with requests.Session() as s:
        s.trust_env=False
        data=fetch(s,auth,reference.index,reference.columns,path)
    issues=crosscheck(data,reference)
    save(path/"differences.json",issues)
    require(not issues,"Alpaca 与主行情有差异，暂停本次输出，详见 "+str(path/"differences.json"))
    return dict(status="SIP 核验通过",batch=path.name,start=str(reference.index[0].date()),
                end=str(reference.index[-1].date()),symbols=len(data),manifest=digest((path/"manifest.json").read_bytes()))
