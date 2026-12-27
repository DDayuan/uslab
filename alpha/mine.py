"""Launch one or two native local formula searches on a frozen reproduction batch."""
from datetime import datetime,timezone
import json,argparse
from .local import launch
from .run import save,HERE
from .data import sha
from .memory import read_history,read_trials,merge

def refresh(src):
    folder=HERE/'mined'/src.name
    registry=json.loads((src/'registry.json').read_bytes())
    reviews=[r['review']['mechanism'] for r in registry if 'review' in r]
    combined=merge(registry,read_trials(folder),reviews)
    # Derived index only. Experiment records and archived results stay immutable.
    save(folder/'index.json',combined)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('batch')
    parser.add_argument('--model',choices=['0.6b','8b'],default='8b')
    parser.add_argument('--focus',action='store_true',help='Select parents from 020,046,101; reversal then continuation')
    parser.add_argument('--trials',type=int,choices=[1,2],default=1)
    args=parser.parse_args()
    repo=HERE/'reproduction'
    src=(repo/args.batch).resolve()
    if src.parent!=repo.resolve():raise ValueError('invalid batch')
    manifest=json.loads((src/'complete.json').read_bytes())
    for k in ('registry.json','lock.json','tech.csv','tech.npz'):
        if sha(src/k)!=manifest[k]:raise ValueError(k)
    out=HERE/'mined'/src.name/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True)
    history=read_history(out.parent)
    parents={'A020','A046','A101'} if args.focus else {
        r['id'] for r in json.loads((src/'registry.json').read_bytes()) if r.get('engine')=='paper_dsl_v1'}
    if len(parents-{r['parent'] for r in history})<args.trials:
        raise ValueError('not enough untested parents for this request; review prior experiments first')
    save(out/'history.json',history)
    print(out,flush=True)
    save(out/'lock.json',dict(source=sha(src/'complete.json'),history=sha(out/'history.json'),trials=args.trials,
         model=args.model,focus=args.focus,wasm_host=sha(HERE/'scalar.cjs'),
         inputs={f.name:sha(f) for f in HERE.glob('*.py')},horizon=20,delay=2,scope='historical only'))
    launch(out,src,args.trials,size=args.model,focus=args.focus)
    refresh(src)
    save(out/'complete.json',{p.relative_to(out).as_posix():sha(p) for p in out.rglob('*') if p.is_file()})

if __name__=='__main__':main()
