"""Local-only workflow. Run from uslab with python -m fundamentals.run."""
import argparse,json
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import pandas as pd
from audit import require
from feeds import digest
from sessions import review_dates,next_session
from .collect import ROOT,collect,UNIVERSE,ALL
from .data import build,START,METRICS,BASE,COMPONENTS
from .research import HERE,companies,TRENDS
from .replay import experiment,ic_panel,summarize,seasonal,sensitivity,GOAL

def clean(x):
    if isinstance(x,dict):return {k:clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [clean(a) for a in x]
    if isinstance(x,np.generic):x=x.item()
    if isinstance(x,float) and not np.isfinite(x):return None
    return x

def dump(obj):
    return json.dumps(clean(obj),ensure_ascii=False,allow_nan=False,separators=(",",":"))

def generate(folder,out):
    m,px,past,cur,hist,checks=build(folder)
    ranks,wide,models,ledger,windows,nav=experiment(px,past,cur)
    panel=pd.concat([ic_panel(past,u) for u in [UNIVERSE,ALL]],ignore_index=True)
    validation=summarize(panel,past)
    errors,forecasts=seasonal(hist,START,m["session"])
    exclusions=sensitivity(px,past)
    rows=companies(folder,m,past,cur,ranks,wide)
    review=review_dates(m["session"])[0]
    core=past[past.t.isin(UNIVERSE)]
    coverage=dict(total=len(core),selected=len(core.dropna(subset=list(COMPONENTS))),
                  complete=len(core.dropna(subset=list(METRICS))),keys=list(COMPONENTS))
    result=dict(id=m["id"],close=m["session"],received=m["finished"],review=review,trade=next_session(review),
                coverage=coverage,
                goal=GOAL,start=START,sessions=len(px),months=past.signal.nunique(),trades=sorted(ledger.trade.unique()),
                formulas=METRICS,validation=validation,forecasts=forecasts,companies=rows,models=models,exclusions=exclusions,
                nav=dict(days=nav.index.strftime("%Y-%m-%d").tolist(),series=nav.T.values.tolist()))
    export={"factors":past,"validation":pd.DataFrame(validation),"monthly":panel,"weights":ledger,
            "annual":windows,"nav":nav.rename_axis("date").reset_index(),"seasonal":errors,
            "backtest":pd.json_normalize(models),"companies":pd.json_normalize(rows),
            "prices":pd.DataFrame(checks).T.rename_axis("t").reset_index(),"exclusions":pd.DataFrame(exclusions)}
    for name,df in export.items():df.to_csv(out/(name+".csv"),index=False,encoding="utf-8-sig")
    data=dump(result)
    (out/"research.json").write_text(data,encoding="utf8")
    html=HERE/"template.html"
    page=html.read_text("utf8").replace("__RESEARCH__",data.replace("<",r"\u003c"))
    (out/"index.html").write_text(page,encoding="utf8")
    files=[*HERE.glob("*.py"),*HERE.glob("*.json"),*HERE.glob("*.html"),HERE/"PROTOCOL.md",TRENDS/"manifest.json",
           *sorted((HERE.parent/"forward"/"inputs").glob("*.json"))]
    files+=[HERE.parent/x for x in ["sessions.py","feeds.py","audit.py","cashroa/filings.py","cashroa/replay.py",
                                    "factorlab/data.py","tech/market.py","tech/facts.py","forward/actuals.py",
                                    "forward/model.py","forward/consensus.py","revisions/ledger.py"]]
    manifest=dict(archive=m,previous=BASE.name,previousSHA=digest((BASE/"manifest.json").read_bytes()),
                  code={f.relative_to(HERE.parent).as_posix():digest(f.read_bytes()) for f in files},
                  outputs={p.name:digest(p.read_bytes()) for p in out.iterdir()})
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf8")
    print(m["session"],len(rows),len(validation),len(ledger),len(errors),flush=True)

def main():
    p=argparse.ArgumentParser()
    g=p.add_mutually_exclusive_group()
    g.add_argument("--batch")
    g.add_argument("--collect",action="store_true")
    args=p.parse_args()
    if args.collect:folder=collect()
    elif args.batch:folder=ROOT/args.batch
    else:folder=max(f.parent for f in ROOT.glob("*/manifest.json"))
    dest=HERE/"output"
    with TemporaryDirectory(dir=HERE) as tmp:
        path=Path(tmp)
        generate(folder,path)
        require((path/"index.html").exists(),"缺少模板")
        dest.mkdir(exist_ok=True)
        for f in sorted(path.iterdir(),key=lambda item:item.name=="index.html"):f.replace(dest/f.name)
    print(dest/"index.html")

if __name__=="__main__":main()
