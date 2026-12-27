"""python -m risklab.run [--collect] [--alpaca | --check-only]"""
from pathlib import Path
import argparse,json
from feeds import digest,save
from .sources import collect,load,ARCHIVE,STORE

HERE=Path(__file__).resolve().parent
def main():
    ap=argparse.ArgumentParser()
    opts=ap.add_mutually_exclusive_group()
    opts.add_argument("--collect",action="store_true")
    opts.add_argument("--batch")
    mode=ap.add_mutually_exclusive_group()
    mode.add_argument("--alpaca",action="store_true",help="request Paper API keys in a local interactive terminal")
    mode.add_argument("--check-only",action="store_true",help="check Alpaca SIP prices only, without running any model")
    args=ap.parse_args()
    if args.batch and not args.batch.replace("T","").isdigit():ap.error("批次名称异常")
    folder=collect() if args.collect else STORE/args.batch if args.batch else max((p.parent for p in STORE.glob("*/manifest.json")),default=None)
    if folder is None:ap.error("没有行情批次，请先运行 python -m risklab.run --collect --check-only")
    if args.check_only:
        print("Checking local batch",folder.name,flush=True)
        try:
            status=load(folder,True,quotes_only=True)
        except (ValueError,OSError) as err:
            ap.error(str(err))
        print("Alpaca SIP OK",status["start"],"to",status["end"],status["symbols"],"symbols")
        return
    from .risk import evaluate
    m,px,frame,checks,status=load(folder,args.alpaca)
    files=dict(sources=checks,**evaluate(px,frame))
    tag=status.get("batch","base")
    dest=HERE/"output"/m["id"]/"risk"/tag
    dest.mkdir(parents=True,exist_ok=True)
    outputs={}
    for key,v in files.items():
        f=dest/(key+".csv")
        v.to_csv(f,index=False,encoding="utf-8-sig")
        outputs[f.name]=digest(f.read_bytes())
    code=[*HERE.glob("*.py"),HERE/"PLAN.md",*[HERE.parent/p for p in
         ["fundamentals/data.py","fundamentals/collect.py","fundamentals/replay.py","cashroa/replay.py",
          "cashroa/filings.py","factorlab/data.py","horizon/model.py","forward/actuals.py","tech/market.py",
          "tech/facts.py","sessions.py","audit.py","feeds.py"]]]
    manifests={p.name:digest((p/"manifest.json").read_bytes()) for p in [ARCHIVE,folder]}
    save(dest/"manifest.json",dict(close=m["session"],alpaca=status,inputs=manifests,
            code={p.relative_to(HERE.parent).as_posix():digest(p.read_bytes()) for p in code},outputs=outputs))
    print(m["session"],dest,status)
    for key in ["risk","scores"]:print(files[key].round(5).to_string(index=False))
    print(files["contribution"].query("model=='top5'").round(4).to_string(index=False))

if __name__=="__main__":main()
