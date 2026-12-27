"""Isolate the Qwen review from other trials and restrict the payload to approved aggregates."""
import csv,json,os,socket,subprocess,sys,time,urllib.request
from datetime import datetime,timezone
from events.run_qwen import BASE,ROOT,MODELS,digest
from .guard import aggregate

def main(batch):
    parent=ROOT/'alpha'/'output'
    src=(parent/batch).resolve()
    if src.parent!=parent.resolve():raise ValueError('batch path')
    manifest=json.loads((src/'complete.json').read_bytes())
    for name in ['tech/metrics.csv','registry.json','lock.json']:
        if digest(src/name)!=manifest[name]:raise ValueError('modified '+name)
    registry=json.loads((src/'registry.json').read_bytes())
    if not any(r['id']=='A006L' and r['parent']=='A006' and
               r['normalized']=='(-1*correlation(open,volume,60))' for r in registry):
        raise ValueError('formula mismatch')
    with (src/'tech/metrics.csv').open() as f:
        data=aggregate(csv.DictReader(f))
    out=ROOT/'alpha'/'reviews'/src.name/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True)
    print(out,flush=True)
    (out/'validation.json').write_text(json.dumps(data))
    (out/'manifest.sha256').write_text(digest(src/'complete.json'))
    launch(out)

def select_model(size):
    files={'0.6b':'Qwen3-0.6B-Q8_0.gguf','8b':'Qwen3-8B-Q4_K_M.gguf'}
    if size not in files:raise ValueError('unsupported model')
    return BASE/files[size]

def launch(out,source=None,trials=1,*,size='0.6b',focus=False,correction=False):
    module='alpha.correct' if correction else ('alpha.agent' if source is None else 'alpha.evolve')
    model=select_model(size)
    if not model.is_file():raise FileNotFoundError('missing '+model.name+'; run python -m alpha.fetch8')
    if digest(model)!=MODELS[model.name]:raise ValueError('model changed')
    server=BASE/'runtime'/'llama-server.exe'
    env={k:v for k,v in os.environ.items() if k.upper() in {
        'SYSTEMROOT','USERPROFILE','PATH','TEMP','TMP','WINDIR','COMSPEC','APPDATA','LOCALAPPDATA','PROGRAMDATA',
        'PROGRAMFILES','HOMEDRIVE','HOMEPATH','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE'}}
    env.update(LLM_LOCAL_ONLY='1',DO_NOT_TRACK='1',OTEL_SDK_DISABLED='true',LITELLM_LOCAL_MODEL_COST_MAP='True',
        PREFECT_SERVER_ANALYTICS_ENABLED='false',PYTHONUTF8='1',QWEN_GGUF=model.name,QWEN_SHA=MODELS[model.name],
        ALPHA_REVIEW=str(out))
    if source is not None:
        env.update(ALPHA_SOURCE=str(source),ALPHA_TRIALS=str(trials),ALPHA_FOCUS=str(int(focus)))
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with socket.socket() as s:s.bind(('127.0.0.1',18089))
    with (out/'server.log').open('w') as log,(out/'rd.log').open('w') as rd:
        proc=subprocess.Popen([str(server),'-m',str(model),'-ngl','28' if size=='8b' else '99','-c','4096','-np','1',
            '--host','127.0.0.1','--port','18089','-a','qwen3-local','--device','Vulkan0','--reasoning','off',
            '--no-webui'],cwd=server.parent,env=env,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(90):
                if proc.poll() is not None:raise RuntimeError('server failed')
                try:
                    with client.open('http://127.0.0.1:18089/health',timeout=1) as r:
                        if r.status==200:break
                except OSError:time.sleep(1)
            else:raise TimeoutError('server startup')
            # Ephemeral RD-Agent checkpoint signing key for this isolated, non-resumable run.
            if source is not None:
                import secrets
                env['ARTIFACT_SIGNING_KEY']=secrets.token_hex(32)
            subprocess.run([str(ROOT/'.test/rdlab/Scripts/python.exe'),'-X','utf8','-m',module],
                           cwd=ROOT,env=env,stdout=rd,stderr=rd,check=True,timeout=540*trials)
            print((out/'result.json').read_text())
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=20)

if __name__=='__main__':main(sys.argv[1])
