"""Loopback-only, read-only access to Phase A and archived research reports."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import webbrowser
from http.client import HTTPConnection

BASE=Path(__file__).resolve().parent.parent
PORT=8766
TITLE="衡远 · 基本面研究台"
AREAS={
    "fundamentals":"output",
    "cashroa":"output/20261216T002545-retry",
    "factorlab":"output/20261216T002545-retry",
    "relab":"output","revisions":"output","sources_lab":"output",
}
TYPES={".html":"text/html",".csv":"text/csv",".md":"text/plain",".json":"application/json"}

def routes():
    files={}
    for key,sub in AREAS.items():
        root=BASE/key
        folder=root/sub
        for item in folder.glob("*"):
            if item.name=="index.html" or item.suffix in (".csv",".md") or item.name in ("manifest.json","history.json","research.json"):
                files["/"+item.relative_to(BASE).as_posix()]=item
                if key=="fundamentals":files["/"+item.name]=item
        for name in ("PROTOCOL.md","README.md","evidence.json"):
            path=root/name
            if path.is_file():files[f"/{key}/{name}"]=path
        files[f"/{key}/{sub}/"]=folder/"index.html"
    files["/PROTOCOL.md"]=BASE/"fundamentals"/"PROTOCOL.md"
    files["/"]=BASE/"fundamentals"/"output"/"index.html"
    return files

class Reports(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.do_GET()
    def do_GET(self):
        if self.headers.get("Host") not in {f"{h}:{self.server.server_port}" for h in ("127.0.0.1","localhost")}:
            return self.send_error(403)
        name=self.path.partition("?")[0]
        file=self.server.pages.get(name)
        if file is None or not file.resolve().is_relative_to(BASE) or not file.is_file():
            return self.send_error(404)
        body=file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type",TYPES[file.suffix]+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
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
