"""Validate the private distribution and archive one complete research batch."""
import argparse
from datetime import datetime,timedelta
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import zipfile
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
ET=ZoneInfo("America/New_York")
MIB=1024*1024


def log(message):
    print(message)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a",encoding="utf-8") as f:
            print(message,file=f)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def verify_bundle(root=ROOT):
    receipt=root/"cloud/bundle.json"
    if not receipt.is_file():
        raise ValueError("此目录没有部署清单。请先生成并解压私有部署包。")
    files=json.loads(receipt.read_text(encoding="utf-8"))
    required={"tech/server.py","tech/strategy.py","forward/run.py","forward/template.html","requirements.lock"}
    if not required.issubset(files) or any((root/n).exists() for n in ("portfolio.py","tech/plan.py","app.py")):
        raise ValueError("禁止在含本地账户模块或缺少计算模块的目录中发布")
    for name,expected in files.items():
        path=root/name
        if root not in path.resolve().parents or path.is_symlink() or digest(path)!=expected:
            raise ValueError("分发文件发生变化 "+name)
    return files


def session_due(scheduled,clock=None):
    from sessions import calendar,completed
    now=(clock or datetime.now(ET)).astimezone(ET)
    latest=completed(now)
    if not scheduled:
        return latest,True
    # Allow a scheduled run to be dispatched late, including after local midnight.
    intended=(now-timedelta(hours=6)).date().isoformat()
    if not calendar().is_session(intended):
        return latest,False
    if intended!=latest:
        raise ValueError("等待目标交易日收盘后再更新")
    return latest,True


def check():
    verify_bundle()
    latest,run=session_due(os.environ.get("GITHUB_EVENT_NAME")=="schedule")
    if os.getenv("GITHUB_OUTPUT"):
        with Path(os.environ["GITHUB_OUTPUT"]).open("a",encoding="utf-8") as f:
            print("run="+str(run).lower(),file=f)
    log(("准备核验美股收盘日 " if run else "今日休市，跳过更新。最近收盘日 ")+latest)


def archive():
    from forward import consensus
    from forward.run import report_csv
    from tech.market import sources
    from tech.server import state
    bundle=verify_bundle()
    result=state()
    if not result.get("valid"):
        raise ValueError("当前批次不可用 "+result.get("error","更新未完成"))
    manifest=result["sources"]
    day=result["expected"]
    batch=result["report"]["id"]
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-z0-9]+",batch) or manifest["session"]!=day or manifest["id"]!=batch:
        raise ValueError("快照编号或日期不一致")
    names=set(manifest["files"])
    if names!=set(dict(sources(day))) or manifest.get("errors"):
        raise ValueError("本次归档需要完整的行情、第三方复核、汇率和 SEC 数据")
    output=ROOT/"forward/output"
    items=("index.html","ready.json","report.json","forecast.csv")
    if any((output/n).is_symlink() or not (output/n).is_file() for n in items):
        raise ValueError("前瞻报告四项产物未就绪")
    page=output/"index.html"
    if not page.is_file() or page.is_symlink() or day not in page.read_text(encoding="utf-8"):
        raise ValueError("前瞻报告缺失或未标出当前行情日期")
    path=ROOT/"cache/tech"/batch
    if page.stat().st_mtime_ns<(path/"research.json").stat().st_mtime_ns:
        raise ValueError("前瞻报告早于最新核验批次")
    payload=json.loads((output/"report.json").read_text(encoding="utf-8"))
    from forward.run import validate
    validate(payload)
    ready=json.loads((output/"ready.json").read_text(encoding="utf-8"))
    if (ready["id"]!=batch or payload["id"]!=batch or payload["day"]!=day or
            ready["sha256"]!=digest(page) or ready["report"]!=digest(output/"report.json") or
            report_csv(payload).encode("utf-8-sig")!=(output/"forecast.csv").read_bytes()):
        raise ValueError("前瞻报告批次或摘要不匹配")
    if not re.fullmatch(r"\d{8}T\d{6,12}",payload["consensus"]):
        raise ValueError("机构预期批次名无效")
    estimates=ROOT/"cache/consensus"/payload["consensus"]
    tickers=consensus.load(estimates,day)
    if len(payload["rows"])!=len(tickers) or {r["t"] for r in payload["rows"]}!=set(tickers):
        raise ValueError("前瞻股票池不完整")
    base=ROOT/"cloud/artifacts"
    out=base/"report"
    out.mkdir(parents=True,exist_ok=False)
    raw=base/("snapshot-"+batch+".zip")
    with zipfile.ZipFile(raw,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.write(path.parent/"current.json","cache/tech/current.json")
        for name in sorted(names|{"manifest.json","models.json","research.json"}):
            z.write(path/name,"cache/tech/"+batch+"/"+name)
        for name in sorted({"manifest.json"}|{t+".html" for t in tickers}):
            z.write(estimates/name,"cache/consensus/"+estimates.name+"/"+name)
    if raw.stat().st_size>65*MIB or sum((output/n).stat().st_size for n in items)>6*MIB:
        raise ValueError("产物超过单次存储保护值，检查数据规模与可用额度")
    for name in items:
        (out/name).write_bytes((output/name).read_bytes())
    (out/"manifest.json").write_bytes((path/"manifest.json").read_bytes())
    (out/"consensus-manifest.json").write_bytes((estimates/"manifest.json").read_bytes())
    receipt={
        "session":day,"batch":batch,"gitCommit":os.getenv("GITHUB_SHA"),
        "runId":os.getenv("GITHUB_RUN_ID"),"attempt":os.getenv("GITHUB_RUN_ATTEMPT"),
        "python":platform.python_version(),"engine":result["report"]["code"],
        "bundleSha256":bundle,"snapshotFile":raw.name,"snapshotSha256":digest(raw),
        "consensusBatch":estimates.name,"consensusSha256":digest(out/"consensus-manifest.json"),
        "indexSha256":digest(page),"manifestSha256":digest(out/"manifest.json"),
        "outputsSha256":{n:digest(out/n) for n in items},
    }
    (out/"audit.json").write_text(json.dumps(receipt,indent=2,sort_keys=True),encoding="utf-8")
    log(f"美东 {day} 收盘 · 批次 {batch} · {len(names)} 份基础数据与 {len(tickers)} 份预期 · 压缩后 {raw.stat().st_size/MIB:.1f} MiB")
    log("成功上传后可在本次运行的 Artifacts 中下载报告。报告保留 14 天，原始批次保留 2 天。")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("check","archive"))
    args=parser.parse_args()
    (check if args.command=="check" else archive)()
