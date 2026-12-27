"""Start the verified localhost-only Qwen service, run two RD-Agent trials, then release GPU."""
import hashlib,json,os,subprocess,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/".test"/"localq"
MODELS={"Qwen3-0.6B-Q8_0.gguf":"9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031",
        "Qwen3-8B-Q4_K_M.gguf":"d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"}
def digest(path):
    with path.open("rb") as h:return hashlib.file_digest(h,"sha256").hexdigest()

def main():
    model=next(BASE/k for k in reversed(MODELS) if (BASE/k).is_file())
    if digest(model)!=MODELS[model.name]:raise ValueError("weight hash mismatch")
    server=next((BASE/"runtime").rglob("llama-server.exe"))
    env=dict(os.environ,LLM_LOCAL_ONLY="1",DO_NOT_TRACK="1",OTEL_SDK_DISABLED="true",LITELLM_LOCAL_MODEL_COST_MAP="True",
             PREFECT_SERVER_ANALYTICS_ENABLED="false",PYTHONUTF8="1",QWEN_GGUF=model.name,QWEN_SHA=MODELS[model.name])
    url="http://127.0.0.1:18089/health"
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    import socket
    with socket.socket() as s:s.bind(("127.0.0.1",18089))
    with (BASE/"server.log").open("w",encoding="utf8") as log:
        p=subprocess.Popen([str(server),"-m",str(model),"-ngl","99","-c","4096","-np","1","--host","127.0.0.1","--port","18089",
                            "-a","qwen3-local","--device","Vulkan0","--reasoning","off","--no-webui"],cwd=server.parent,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(120):
                if p.poll() is not None:raise RuntimeError("server exited; see server.log")
                try:
                    with client.open(url,timeout=1) as r:
                        if r.status==200:break
                except OSError:time.sleep(1)
            else:raise TimeoutError("server not ready")
            print("Local model ready",model.name,flush=True)
            with (BASE/"rd.log").open("w",encoding="utf8") as rd:
                subprocess.run([str(ROOT/".test/rdlab/Scripts/python.exe"),"-X","utf8","-m","events.local_trials"],
                         cwd=ROOT,env=env,stdout=rd,stderr=rd,check=True,timeout=600)
            print((ROOT/"vintages/local_trials/result.json").read_text(encoding="utf8"))
        finally:
            if p.poll() is None:p.terminate();p.wait(timeout=20)
if __name__=="__main__":main()
