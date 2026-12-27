"""Local-only dashboard and CLI. No broker, secrets, or order endpoints."""
import argparse
from datetime import datetime
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread, Lock
import re
import time
import webbrowser

from audit import audit
from feeds import ROOT, CACHE, NAMES, read, save, digest, verify, acquire, now
from portfolio import plan
from research import build
from sessions import completed

lock = Lock()
last_attempt = 0.
pointer = CACHE / "current.json"
failure = CACHE / "failed.json"


def code_hash():
    return digest(b"".join(p.read_bytes() for p in sorted(ROOT.glob("*.py"))))


def publish(folder):
    report, fits = build(*audit(folder))
    if report["date"] != completed():
        raise ValueError("快照不属于最新已收盘交易日。历史研究可使用 replay")
    report["id"] = folder.name
    report["engine"] = code_hash()
    save(folder/"research.json",report)
    save(folder/"models.json",fits)
    files = {name:digest((folder/name).read_bytes()) for name in ("research.json","models.json","manifest.json")}
    save(pointer, {"id":folder.name,"files":files,"published":now().isoformat()})
    print("已核验",folder.name,report["date"],len(NAMES),"个标的",len(fits),"次拟合",flush=True)


def state():
    result = {"expected":completed(),"busy":lock.locked(),"valid":False}
    if not pointer.exists():
        result["error"] = "尚无通过核验的快照"
    else:
        ref = read(pointer)
        folder = CACHE/ref["id"]
        for name in ("research.json","models.json","manifest.json"):
            if digest((folder/name).read_bytes()) != ref["files"][name]:
                raise ValueError(name+" 与已发布的摘要不符，请重新核验")
        manifest = verify(folder)
        report = read(folder/"research.json")
        result.update(report=report, manifest=manifest, published=ref["published"])
        if report["date"]!=result["expected"]:
            result["error"]="新交易日已收盘，旧快照仅供回看"
        elif report["engine"]!=code_hash():
            result["error"]="研究代码已变化，请重新计算"
    if failure.exists():
        fail = read(failure)
        if fail["at"]>result.get("published",""):
            result["error"]="最近一次刷新未通过。"+fail["error"]
    result["valid"] = not result["busy"] and "error" not in result
    return result


def refresh():
    global last_attempt
    last_attempt = time.monotonic()
    try:
        publish(acquire(completed()))
        return True
    except Exception as ex:
        print("更新失败",ex,flush=True)
        save(failure,{"at":now().isoformat(),"error":str(ex)[:450]})
        return False
    finally:
        lock.release()


def start_update():
    if time.monotonic()-last_attempt<60 or not lock.acquire(False):
        return False
    Thread(target=refresh,daemon=True).start()
    return True


def monitor():
    while True:
        try:
            if not lock.locked() and time.monotonic()-last_attempt>1800 and not state()["valid"]:
                start_update()
        except Exception as e:
            print("校验异常",e,flush=True)
        time.sleep(120)


class Handler(BaseHTTPRequestHandler):
    def send_data(self,obj,code=200,kind="application/json"):
        blob = obj if isinstance(obj,bytes) else json.dumps(obj,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Content-Length",str(len(blob)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        policy="default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
        if kind=="text/html" and self.path.split("?")[0] in ("/forward","/forward/"):
            import base64,hashlib
            scripts=re.findall(b"<script>(.*?)</script>",blob,re.S)
            if len(scripts)==1:
                sha=hashlib.sha256(scripts[0].replace(b"\r\n",b"\n")).digest()
                policy+="; script-src 'sha256-"+base64.b64encode(sha).decode()+"'"
        self.send_header("Content-Security-Policy",policy)
        self.end_headers()
        self.wfile.write(blob)

    def valid_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        name = self.path.split("?")[0]
        if name=="/api/state":
            try:
                return self.send_data(state())
            except Exception as e:
                return self.send_data({"valid":False,"busy":lock.locked(),"error":str(e)})
        if name=="/":
            name="/index.html"
        if name not in ("/index.html","/style.css","/ui.js","/mark.svg"):
            return self.send_error(404)
        self.send_data((ROOT/"web"/name[1:]).read_bytes(),kind={".js":"text/javascript",".svg":"image/svg+xml"}.get(
            (ROOT/name[1:]).suffix,mimetypes.guess_type(name)[0]))

    def do_POST(self):
        if (not self.valid_host() or self.headers.get("Origin")!="http://"+self.headers["Host"]
                or self.headers.get_content_type()!="application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length",0))
            if size<1 or size>4096:
                raise ValueError("请求长度不合规")
            req = json.loads(self.rfile.read(size))
            if self.path=="/api/update":
                return self.send_data({"started":start_update()})
            if self.path!="/api/plan":
                return self.send_error(404)
            s = state()
            if not s["valid"] or req.get("id")!=s["report"]["id"]:
                raise ValueError("数据更新中、已过期或核验失败，请先刷新")
            self.send_data(plan(s["report"],req))
        except Exception as e:
            self.send_data({"error":str(e)},400)

    def log_message(self,*args):
        pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", nargs="?", default="serve", choices=["serve","update","replay","publish","status"])
    p.add_argument("run",nargs="?")
    p.add_argument("--open",action="store_true")
    p.add_argument("--port",type=int,default=8765)
    args = p.parse_args()
    if args.action=="update":
        lock.acquire()
        return 0 if refresh() else 1
    if args.action in ("replay","publish"):
        run = args.run or read(pointer)["id"]
        if not re.fullmatch(r"\d{8}T\d{6}-[a-z0-9]+",run):
            raise ValueError("批次名无效")
        if args.action=="publish":
            publish(CACHE/run)
        else:
            report, models = build(*audit(CACHE/run))
            print(json.dumps({k:report[k] for k in ("date","perf","model","evaluation")},ensure_ascii=False,indent=2))
        return
    if args.action=="status":
        s = state()
        print(s.get("error") or s["report"]["id"],s["expected"],s["valid"])
        if s["valid"]:
            print(json.dumps(plan(s["report"],{}),ensure_ascii=False,indent=2))
        return 0 if s["valid"] else 1
    with ThreadingHTTPServer(("127.0.0.1",args.port),Handler) as http:
        url = f"http://127.0.0.1:{args.port}/"
        print("本机研究台",url,flush=True)
        Thread(target=monitor,daemon=True).start()
        if args.open:
            webbrowser.open(url)
        http.serve_forever()


if __name__=="__main__":
    raise SystemExit(main())
