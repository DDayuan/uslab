"""Local Hengyuan dashboard with explicit daily refresh."""
import argparse
import subprocess
import sys
from threading import Lock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import webbrowser
from http.client import HTTPConnection

BASE=Path(__file__).resolve().parent.parent
PORT=8766
TITLE="衡远 · 基本面研究台"
from .serve import routes,TYPES

class Reports(BaseHTTPRequestHandler):
    updating=Lock()
    def do_POST(self):
        host=self.headers.get('Host')
        if (host not in {f"{h}:{self.server.server_port}" for h in ("127.0.0.1","localhost")}
            or self.path!='/daily-update' or self.headers.get('Origin')!='http://'+host
            or self.headers.get_content_type()!='application/json'
            or self.headers.get('Content-Length')!='2' or self.rfile.read(2)!=b'{}'):
            return self.send_error(403)
        if not self.updating.acquire(False):return self.send_error(409)
        try:
            code=subprocess.call([sys.executable,'-X','utf8','-m','alpha.daily'],cwd=BASE)
            self.send_response(500 if code else 204)
            self.end_headers()
        finally:self.updating.release()
    def do_HEAD(self):
        self.do_GET()
    def do_GET(self):
        if self.headers.get("Host") not in {f"{h}:{self.server.server_port}" for h in ("127.0.0.1","localhost")}:
            return self.send_error(403)
        name=self.path.partition("?")[0]
        file=self.server.pages.get(name)
        if name in ('/','/index.html'):
            from alpha.daily_page import dashboard,render
            try:payload=dashboard()
            except (ValueError,KeyError,OSError):
                payload=dict(expected='',rows=[],old=[],metrics=[],checks=[],names={})
            body=render(payload).encode()
            file=BASE/'index.html'
        elif file is None or not file.resolve().is_relative_to(BASE) or not file.is_file():
            return self.send_error(404)
        else:body=file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type",TYPES[file.suffix]+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if self.command=="GET":self.wfile.write(body)
    def log_message(self,*args):
        pass

def instance(port=PORT):
    s=ThreadingHTTPServer(("127.0.0.1",port),Reports)
    s.pages=routes()
    return s

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--open",action="store_true")
    args=parser.parse_args()
    url=f"http://127.0.0.1:{PORT}/"
    try:s=instance()
    except OSError:
        probe=HTTPConnection("127.0.0.1",PORT,timeout=2)
        try:
            probe.request("GET","/")
            res=probe.getresponse()
            if res.status!=200 or TITLE.encode() not in res.read(1024):raise RuntimeError("8766 端口已被其他服务占用")
        finally:probe.close()
        if args.open:webbrowser.open(url)
        return
    with s:
        print(url,flush=True)
        if args.open:webbrowser.open(url)
        s.serve_forever()

if __name__=="__main__":main()
