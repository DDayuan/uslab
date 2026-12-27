"""Run the two research modules independently. No deployment, aggregation, or trade output."""
import argparse
from datetime import datetime,timezone
from .run import HERE,save
from .tracks import ROOT,PANEL,SOURCE,IND,COVER,SOURCE_BATCH,PARAMS,ROUNDS
from .data import sha
from . import ablation

def run(part):
    files=[ROOT/'cashroa/replay.py',PANEL,SOURCE,COVER,IND,SOURCE_BATCH/'complete.json']
    files.extend(HERE/(k+'.py') for k in ('ab','run','tracks','data','signals','evaluate','factors'))
    if part=='A':
        files.extend([HERE/'ablation.py',ablation.PRIOR])
        study=ablation.study
        config=dict(models=ablation.comparisons(),seeds=ablation.SEEDS,params=PARAMS,rounds=ROUNDS,
                    no_sampling=ablation.seed_options(42,True),primary=[20,2,.001],trend=[100,20])
    elif part=='B':
        from . import independent
        files.extend([HERE/'independent.py',independent.ARCHIVE])
        study=independent.study
        config=independent.CONFIG
    else:raise ValueError('unknown component')
    out=HERE/'ab_results'/part/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out.mkdir(parents=True)
    print(out,flush=True)
    hashes={str(p.relative_to(ROOT)):sha(p) for p in files}
    save(out/'lock.json',dict(inputs=hashes,config=config,automatic_selection=False,part=part))
    study(out)
    if hashes!={str(p.relative_to(ROOT)):sha(p) for p in files}:raise ValueError('source changed')
    save(out/'complete.json',{p.name:sha(p) for p in out.iterdir() if p.is_file()})
    print(part,'verified')
    return out

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('part',choices=['A','B','both'],default='both',nargs='?')
    part=parser.parse_args().part
    for k in ('AB' if part=='both' else part):run(k)
