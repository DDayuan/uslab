"""Public read-only feeds. Persist the exact decoded HTTP bodies before parsing."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from hashlib import sha256
import json
import os
import time
import uuid

import requests

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
NAMES = {"SPY":"标普 500 ETF", "GOOGL":"谷歌 · A 类", "MSFT":"微软", "AAPL":"苹果",
         "AMZN":"亚马逊", "NVDA":"英伟达", "JPM":"摩根大通", "JNJ":"强生", "XOM":"埃克森美孚"}
CIKS = dict(zip(list(NAMES)[1:], [1652044, 789019, 320193, 1018724, 1045810, 19617, 200406, 34088]))
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml"


def now():
    return datetime.now(timezone.utc)


def digest(data):
    return sha256(data).hexdigest()


def save(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def urls(day):
    start = date.fromisoformat(day) - timedelta(days=3653)
    for t in NAMES:
        kind = "etf" if t == "SPY" else "stocks"
        yield f"{t}.nasdaq.json", (f"https://api.nasdaq.com/api/quote/{t}/historical"
            f"?assetclass={kind}&fromdate={start}&todate={day}&limit=5000")
        yield f"{t}.yahoo.json", YAHOO + t + "?interval=1d&range=10y&events=div%2Csplits"
        tag = "e" if t == "SPY" else "s"
        yield f"{t}.check.json", f"https://api.stockanalysis.com/api/symbol/{tag}/{t}/history?range=5Y"
    yield "ecb.xml", ECB
    yield "fx.json", YAHOO + "CNY=X?range=1mo&interval=1d"
    for t, cik in CIKS.items():
        yield f"{t}.sec.json", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"


def acquire(day):
    run = now().strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
    folder = CACHE / run
    folder.mkdir(parents=True)
    manifest = {"id":run, "session":day, "started":now().isoformat(), "files":{}, "errors":{}}

    def download(name, url):
        # Low concurrency. Declare a separate client identity on EDGAR.
        agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 USLab/1.0"
        if name.endswith("sec.json"):
            time.sleep(0.65)
            agent = os.environ.get("SEC_USER_AGENT", "USLab/1.0 personal financial research (Python requests)")
        for attempt in range(2):
            try:
                r = requests.get(url, headers={"User-Agent":agent}, timeout=(8, 30))
                r.raise_for_status()
                if not r.url.startswith("https://") or len(r.content) < 150:
                    raise ValueError("响应过短或协议异常")
                if name.endswith(".json"):
                    r.json()
                elif b"gesmes:Envelope" not in r.content[:400]:
                    raise ValueError("ECB 文档格式异常")
                (folder / name).write_bytes(r.content)
                return {"url":url, "received":now().isoformat(), "httpDate":r.headers.get("Date"),
                        "sha256":digest(r.content), "size":len(r.content)}
            except (requests.RequestException, ValueError) as ex:
                if attempt or getattr(getattr(ex, "response", None), "status_code", 0) in (403, 429):
                    raise
                time.sleep(2)

    with ThreadPoolExecutor(3) as pool:
        jobs = {pool.submit(download, k, u): k for k, u in urls(day)}
        for job in as_completed(jobs):
            k = jobs[job]
            try:
                manifest["files"][k] = job.result()
            except Exception as ex:
                manifest["errors"][k] = str(ex)[:240]
    manifest["finished"] = now().isoformat()
    save(folder / "manifest.json", manifest)
    return folder


def verify(folder):
    manifest = read(folder / "manifest.json")
    expected = dict(urls(manifest["session"]))
    if manifest["id"] != folder.name:
        raise ValueError("批次标识不匹配")
    for name, url in expected.items():
        entry = manifest["files"].get(name)
        if entry is None:
            if name.endswith(("sec.json", "check.json")):
                continue
            raise ValueError(f"{name} 未取得。{manifest['errors'].get(name,'缺少原始记录')}")
        if entry["url"] != url or digest((folder / name).read_bytes()) != entry["sha256"]:
            raise ValueError(f"{name} 来源或 SHA-256 校验失败")
    return manifest
