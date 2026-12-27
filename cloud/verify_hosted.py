"""Owner-only Site smoke test. Token is short-lived, entered via hidden interactive prompt."""
import sys
from getpass import getpass
import json
import requests
from pathlib import Path
from hashlib import sha256
from urllib.parse import urlsplit
from zipfile import ZipFile
from io import BytesIO

def sha(b):
    return sha256(b).hexdigest()

def main():
    origin=sys.argv[1].rstrip("/")
    parsed=urlsplit(origin)
    if parsed.scheme!="https" or parsed.hostname!="hengyuan-research-82n6.lovablekookaburra256.chatgpt.site" or parsed.path or parsed.query or parsed.fragment or parsed.port or parsed.username:
        raise ValueError("unexpected private site origin")
    token=getpass("Site access (hidden): ")
    if not token:raise ValueError("missing service access")
    def call(path,body=None):
        h={"OAI-Sites-Authorization":"Bearer "+token}
        if body is not None:
            h.update({"Content-Type":"application/json","X-Report-SHA256":sha(body)})
        r=requests.request("GET" if body is None else "POST",origin+path,data=body,headers=h,timeout=30,allow_redirects=False)
        if r.status_code!=200:raise ValueError(path+" HTTP "+str(r.status_code))
        return r
    first=call("/status").json()
    blob=call("/runner.zip").content
    repo=Path(__file__).resolve().parents[1]/"hosted"
    assert sha(blob)==first["bundle"]==sha((repo/"runner.zip").read_bytes())
    with ZipFile(BytesIO(blob)) as z:
        assert z.testzip() is None and 'forward/run.py' in z.namelist()
    data=(repo/"initial.json").read_bytes()
    body=json.loads(data)
    assert body["id"]==first["id"] and first["asOf"]<=body["asOf"]
    assert first["version"]==body["version"]=="F2" and first["code"]==body["digest"]
    assert (repo.parent/"forward/output/report.json").read_bytes()==data
    assert (repo.parent/"forward/template.html").read_bytes()==(repo/"template.html").read_bytes()
    if first["source"]=="initial" or first["asOf"]<body["asOf"]:
        assert call("/sync",data).json()["report"]==sha(data)
    after=call("/status").json()
    assert after["source"]=="archive" and after["report"]==sha(data)==sha(call("/report.json").content)
    page=call("/").content.decode("utf-8")
    assert "个人试算" in page and "组合与买入条件已暂停" in page and body["digest"] in page
    study=(repo/"study.json").read_bytes()
    assert study==(repo.parent/"cashroa/output"/body["id"]/"study.json").read_bytes()
    assert call("/study-sync",study).json()["report"]==sha(study)
    assert sha(call("/study.json").content)==sha(study)
    assert json.loads(study)["sourceCode"] in call("/study").content.decode("utf-8")
    print("R1 study verified",sha(study))
    print("OK",after["version"],after["source"],after["day"],after["id"],after["report"],after["bundle"])

if __name__=="__main__":main()
