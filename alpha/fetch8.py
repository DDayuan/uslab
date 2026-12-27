"""Resume only the published Qwen3-8B GGUF. Verify the entire file before promotion."""
import concurrent.futures as cf
import time,requests
from events.run_qwen import BASE,MODELS,digest
NAME='Qwen3-8B-Q4_K_M.gguf'
URL='https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/'+NAME
SIZE=5027783488
PART=32*1024**2
def fetch():
    target=BASE/NAME
    if target.exists():
        if digest(target)!=MODELS[NAME]:raise ValueError('existing file checksum')
        return
    def chunk(i):
        f=BASE/f'{NAME}.{i:04}'
        lo=i*PART
        end=min(SIZE,lo+PART)
        if f.exists() and f.stat().st_size==end-lo:return f
        for trial in range(4):
            try:
                url=URL+('' if trial==0 else f'?download=true&part={i}&try={trial}')
                with requests.get(url,headers={'Range':f'bytes={lo}-{end-1}'},stream=True,timeout=(12,40)) as r:
                    if r.status_code!=206 or r.headers.get('Content-Range')!=f'bytes {lo}-{end-1}/{SIZE}':
                        raise ValueError('response '+str(r.status_code))
                    with f.open('wb') as w:
                        for block in r.iter_content(1024**2):w.write(block)
                if f.stat().st_size==end-lo:return f
            except (ValueError,requests.RequestException) as exc:
                if trial==1:print(i,type(exc).__name__,str(exc)[:12],flush=True)
            time.sleep(trial+1)
        raise RuntimeError(f'part {i} failed')
    count=(SIZE+PART-1)//PART
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        for start in range(0,count,12):
            list(pool.map(chunk,range(start,min(count,start+12))))
            print('complete',min(start+12,count),count,flush=True)
    tmp=BASE/(NAME+'.pending')
    with tmp.open('wb') as out:
        for i in range(count):out.write(chunk(i).read_bytes())
    if digest(tmp)!=MODELS[NAME]:raise ValueError('checksum mismatch')
    tmp.replace(target)
    print('verified',target)
if __name__=='__main__':fetch()
