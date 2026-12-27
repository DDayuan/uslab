"""Local tech-only research server. A failed update invalidates new allocations."""
import argparse
import json
import mimetypes
import time
import webbrowser
from http.server import ThreadingHTTPServer
from threading import Thread,Lock
from pathlib import Path

from app import Handler
from feeds import read, save, digest, now, ROOT
from sessions import completed
from tech.market import CACHE, collect, verify
from tech.strategy import build
from tech.plan import size


def option_example():
    """An immutable education-only quote. It must never become a trading input."""
    file=CACHE.parent/"focus"/"20261215T143726"/"nasdaq.json"
    if not file.exists() or digest(file.read_bytes())!="401d81d7f42e44b3d2563a91629ad7786b5cb1f4bcb2fdf140b7d262e0505d38":
        return None
    data=read(file)["data"]
    legs={}
    for v in data["table"]["rows"]:
        for strike in (380,450):
            if (v.get("drillDownURL") or "").endswith(f"/tsla--280121c{strike:05d}000"):
                legs[strike]=[float(v["c_Bid"]),float(v["c_Ask"])]
    if len(legs)==2:
        return dict(spot=float(data["lastTrade"].split("$")[1].split()[0]),
                    low=legs[380],high=legs[450],expiry="2028-01-21",stamp="2026-12-15 09:37 ET")

BASE=Path(__file__).resolve().parent
POINTER=CACHE/"current.json"
FAIL=CACHE/"failure.json"
busy=Lock()
attempt=None


def signature():
    files=sorted(BASE.glob("*.py"))+[ROOT/n for n in ("audit.py","research.py","feeds.py","sessions.py")]
    return digest(b"".join(f.read_bytes() for f in files))


def publish(folder):
    r,models=build(folder)
    if r["date"]!=completed():raise ValueError("旧交易日快照只允许回放")
    r["code"]=signature()
    save(folder/"models.json",models)
    save(folder/"research.json",r)
    hashes={n:digest((folder/n).read_bytes()) for n in ("manifest.json","models.json","research.json")}
    save(POINTER,dict(id=folder.name,published=now().isoformat(),hashes=hashes))
    print(folder.name,r["date"],r["picks"],flush=True)


def state():
    status=dict(expected=completed(),busy=busy.locked(),valid=False)
    try:
        if not POINTER.exists():raise ValueError("待完成首次核验")
        ref=read(POINTER)
        folder=CACHE/ref["id"]
        for name in ("manifest.json","models.json","research.json"):
            if digest((folder/name).read_bytes())!=ref["hashes"][name]:
                raise ValueError(name+" 摘要校验失败")
        status["sources"]=verify(folder)
        r=read(folder/"research.json")
        status["report"]=r
        status["example"]=option_example()
        if r["code"]!=signature():raise ValueError("计算代码变更，请重算")
        if r["date"]!=status["expected"]:raise ValueError("美股已产生新收盘，暂停旧计划")
        if FAIL.exists() and read(FAIL)["at"]>ref["published"]:raise ValueError(read(FAIL)["error"])
        status["valid"]=not status["busy"]
    except Exception as e:
        status["error"]=str(e)
        if not POINTER.exists() and FAIL.exists():status["error"]=read(FAIL)["error"]
    return status


def refresh():
    global attempt
    attempt=time.monotonic()
    try:
        publish(collect())
        return True
    except Exception as e:
        save(FAIL,{"at":now().isoformat(),"error":str(e)[:400]})
        print("刷新失败",e,flush=True)
        return False
    finally:
        busy.release()


def start(seconds):
    if attempt is not None and time.monotonic()-attempt<seconds:return False
    if not busy.acquire(False):return False
    Thread(target=refresh,daemon=True).start()
    return True


def monitor():
    tried=None
    while True:
        if not busy.locked():
            s=state()
            if not s["valid"]:start(1800)
            elif (ROOT/"forward"/"run.py").exists():
                import subprocess,sys
                batch=s["report"]["id"]
                target=ROOT/"forward"/"output"/"ready.json"
                if tried!=batch and (not target.exists() or read(target).get("id")!=batch):
                    tried=batch
                    subprocess.run([sys.executable,"-X","utf8","-m","forward.run"],cwd=ROOT)
        time.sleep(120)


class Tech(Handler):
    def do_GET(self):
        if not self.valid_host():return self.send_error(403)
        name=self.path.split("?")[0]
        if name in ("/forward","/forward/"):
            folder=ROOT/"forward"/"output"
            try:
                s=state()
                ref=read(folder/"ready.json")
                body=(folder/"index.html").read_bytes()
                if not s["valid"] or ref["id"]!=s["report"]["id"] or digest(body)!=ref["sha256"]:
                    raise ValueError("stale")
                return self.send_data(body,kind="text/html")
            except (OSError,ValueError,KeyError):
                return self.send_data("<meta charset=utf-8><p>前瞻报告等待最新批次核验完成，请稍后刷新。</p>".encode(),kind="text/html")
        if name=="/api/state":return self.send_data(state())
        if name=="/":name="/index.html"
        if name not in ("/index.html","/ui.js","/style.css","/mark.svg"):return self.send_error(404)
        path=BASE/"web"/name[1:]
        if name=="/mark.svg":path=ROOT/"web"/"mark.svg"
        self.send_data(path.read_bytes(),kind={".js":"text/javascript",".svg":"image/svg+xml"}.get(path.suffix,mimetypes.guess_type(name)[0]))

    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin")!="http://"+self.headers["Host"] or self.headers.get_content_type()!="application/json":
            return self.send_error(403)
        try:
            n=int(self.headers.get("Content-Length",0))
            if not 1<=n<=8192:raise ValueError("请求过长")
            req=json.loads(self.rfile.read(n))
            if self.path=="/api/update":return self.send_data({"started":start(90)})
            if self.path!="/api/plan":return self.send_error(404)
            s=state()
            if not s["valid"] or s["report"]["id"]!=req.get("id"):raise ValueError("数据更新中或过期，重新核验后可试算")
            self.send_data(size(s["report"],req))
        except Exception as e:self.send_data({"error":str(e)},400)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",nargs="?",default="serve",choices=["serve","publish","replay","status","update"])
    p.add_argument("run",nargs="?")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--open",action="store_true")
    args=p.parse_args()
    if args.action=="update":
        busy.acquire()
        return 0 if refresh() else 1
    if args.action=="status":
        s=state()
        print(s["expected"],s.get("error",""),s["valid"])
        if s["valid"]:print(s["report"]["id"],size(s["report"],{}))
        return 0 if s["valid"] else 1
    if args.action in ("publish","replay"):
        folder=(CACHE/(args.run or read(POINTER)["id"])).resolve()
        if folder.parent!=CACHE.resolve():raise ValueError("批次目录不正确")
        if args.action=="publish":publish(folder)
        else:
            report,_=build(folder)
            print(json.dumps({"date":report["date"],"picks":report["picks"],"stats":report["stats"],"plan":size(report,{})},ensure_ascii=False,indent=2))
        return
    with ThreadingHTTPServer(("127.0.0.1",args.port),Tech) as server:
        print(f"http://127.0.0.1:{args.port}/",flush=True)
        Thread(target=monitor,daemon=True).start()
        if args.open:webbrowser.open(f"http://127.0.0.1:{args.port}/")
        server.serve_forever()


if __name__=="__main__":
    raise SystemExit(main())
