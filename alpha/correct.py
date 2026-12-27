"""One offline repair per unique failed operator. No training or registration."""
import json,os
from pathlib import Path

if __name__=='__main__':
    from .evolve import OUT,correct_once
    request=json.loads((OUT/'repair.json').read_bytes())
    result=correct_once(OUT,request['code'],request['reason'])
    (OUT/'result.json').write_text(json.dumps(dict(result,model=os.environ['QWEN_GGUF'],
        weight_hash=os.environ['QWEN_SHA']),indent=2),encoding='utf8')
else:
    from .local import launch
    from .run import HERE,save,sha
    from datetime import datetime,timezone

    def repair(src,run):
        path=HERE/'mined'/src.name/run
        manifest=json.loads((path/'complete.json').read_bytes())
        tasks={}
        for f in path.glob('trial*/operator_review.json'):
            code=f.with_name('proposal.py.txt')
            for file in (f,code):
                if sha(file)!=manifest[file.relative_to(path).as_posix()]:raise ValueError('modified trial')
            check=json.loads(f.read_bytes())
            if check['status']=='rejected':
                tasks[code.read_text(encoding='utf8')]=check['reason']
        for code,reason in tasks.items():
            out=HERE/'repairs'/run/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            out.mkdir(parents=True)
            print(out,flush=True)
            save(out/'repair.json',dict(code=code,reason=reason,origin=sha(path/'complete.json')))
            launch(out,src,size='8b',correction=True)
            save(out/'complete.json',{f.name:sha(f) for f in out.iterdir() if f.is_file()})
