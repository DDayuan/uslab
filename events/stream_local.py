import requests,sys,json,time,zipfile,hashlib
from pathlib import Path
root=Path(".test/localq")
if sys.argv[1]=="server":
 a=json.loads((root/"release.json").read_bytes())
 name,url,size,sha=a["name"],a["browser_download_url"],a["size"],a["digest"][7:]
else:
 name,url,size,sha=sys.argv[1:5]
 size=int(size)
f=root/name
p=root/(name+".stream")
for i in range(25):
 n=p.stat().st_size if p.exists() else 0
 if f.exists() or n==size:break
 try:
  with requests.get(url,headers={"Range":f"bytes={n}-"} if n else {},stream=True,timeout=(18,75)) as r:
   r.raise_for_status()
   if n and not r.headers.get("Content-Range","").startswith(f"bytes {n}-"):raise ValueError("resume")
   if not n and r.status_code!=200:raise ValueError("not complete")
   with p.open("ab") as w:
    for part in r.iter_content(262144):
     n+=len(part)
     if n>size:raise ValueError("incorrect size")
     w.write(part)
     if n%16777216==0:print(n,size,flush=True)
 except requests.RequestException as e:
  print(type(e).__name__,n,flush=True)
  time.sleep(2)
with (f if f.exists() else p).open('rb') as h:
 if hashlib.file_digest(h,"sha256").hexdigest()!=sha:raise ValueError("digest mismatch")
if not f.exists():p.replace(f)
print(f,"verified",flush=True)
if sys.argv[1]=="server":
 zipfile.ZipFile(f).extractall(root/"runtime")
 print(list((root/"runtime").rglob("llama-server.exe")))
