from pathlib import Path
import requests,hashlib,time,concurrent.futures,zipfile,json,sys
root=Path(".test/localq")
root.mkdir(parents=True,exist_ok=True)
def fetch(url,name,size,digest):
 f=root/name
 if not f.exists():
  step=32*1024**2
  def grab(i):
   lo=i*step; hi=min(size,lo+step)-1
   part=root/(name+".%04d"%i)
   if part.exists() and part.stat().st_size==hi-lo+1:return
   for j in range(7):
    try:
     with requests.get(url,headers={"Range":f"bytes={lo}-{hi}"},timeout=(14,50),stream=True) as r:
      if r.status_code==200 and size<=step:pass
      elif r.status_code!=206 or not r.headers.get("Content-Range","").startswith(f"bytes {lo}-{hi}/"):raise ValueError(str(r.status_code))
      buf=r.content
      if len(buf)!=hi-lo+1:raise ValueError("length")
      part.write_bytes(buf)
      return
    except Exception as ex:
     if j in [1,5]:print(i,type(ex).__name__,str(ex)[:4],flush=True)
     time.sleep(1+j)
   raise RuntimeError(i)
  indices=range((size+step-1)//step)
  with concurrent.futures.ThreadPoolExecutor(3) as pool:
   for i,job in enumerate(concurrent.futures.as_completed([pool.submit(grab,x) for x in indices])):
    job.result()
    if i%10==0:print(i+1,len(indices),flush=True)
  tmp=root/(name+".pending")
  with tmp.open("wb") as out:
   for i in indices:out.write((root/(name+".%04d"%i)).read_bytes())
  with tmp.open("rb") as h:
   if hashlib.file_digest(h,"sha256").hexdigest()!=digest:raise ValueError("checksum")
  tmp.replace(f)
  for i in indices:(root/(name+".%04d"%i)).unlink()
 with f.open("rb") as h:
  if hashlib.file_digest(h,"sha256").hexdigest()!=digest:raise ValueError("checksum")
 print(name,"verified",flush=True)
 return f
if sys.argv[1]=="model":
 name="Qwen3-8B-Q4_K_M.gguf"
 fetch("https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/"+name,name,5027783488,"d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785")
else:
 for i in range(5):
  try:
   info=requests.get("https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b13604",timeout=35).json()
   asset=next(a for a in info["assets"] if "win-vulkan-x64.zip" in a["name"])
   break
  except Exception as e:print(type(e).__name__,flush=True)
 else:raise RuntimeError("release metadata unavailable")
 print(asset["name"],asset["size"],flush=True)
 (root/"release.json").write_text(json.dumps(asset))
 z=fetch(asset["browser_download_url"],asset["name"],asset["size"],asset["digest"].split(":")[1])
 zipfile.ZipFile(z).extractall(root/"runtime")
 print(list((root/"runtime").rglob("llama-server.exe")))
