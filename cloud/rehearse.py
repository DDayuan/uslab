"""Rehearse the private distribution using only verified local cached inputs."""
import argparse
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

from cloud import package,release
from feeds import read,save
from forward.consensus import load
from tech.market import CACHE,verify
from sessions import completed

ROOT=package.ROOT
BUILD=ROOT/"cloud/build"


def stage(source,destination,names):
    destination.mkdir(parents=True)
    for name in names:
        path=source/name
        if source!=path.resolve().parent or path.is_symlink():
            raise ValueError("快照目录或输入路径不正确")
        shutil.copyfile(path,destination/name)


def run(consensus):
    batch=read(CACHE/"current.json")["id"]
    if not re.fullmatch(r"\d{8}T\d{6}-[a-z0-9]+",batch) or not re.fullmatch(r"\d{8}T\d{6,12}",consensus):
        raise ValueError("批次编号无效")
    prices=CACHE/batch
    raw=verify(prices)
    if raw["session"]!=completed():
        raise ValueError("预演需要最近一次收盘的核验批次")
    estimates=CACHE.parent/"consensus"/consensus
    tickers=load(estimates,raw["session"])
    deploy=BUILD/"uslab.zip"
    sha=package.build(deploy)
    print("私有包 SHA-256",sha,flush=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as d:
        work=Path(d)
        with zipfile.ZipFile(deploy) as z:
            z.extractall(work)
        release.verify_bundle(work)
        stage(prices,work/"cache/tech"/batch,[*raw["files"],"manifest.json"])
        stage(estimates,work/"cache/consensus"/consensus,["manifest.json",*[t+".html" for t in tickers]])
        env={k:v for k,v in os.environ.items() if k.upper() in
             {"PATH","WINDIR","TEMP","TMP","TMPDIR","SYSTEMROOT","COMSPEC","PATHEXT","LANG","LC_ALL"}}
        env.update(USLAB_CLOUD="1",PYTHONUTF8="1",GITHUB_EVENT_NAME="workflow_dispatch")
        def python(*args):
            subprocess.run([sys.executable,"-X","utf8",*args],cwd=work,env=env,check=True,timeout=300)
        python("-m","cloud.release","check")
        # Rebuild the strategy with the distribution's own code and original snapshot id.
        python("-c","import sys; from tech.server import CACHE,publish; publish(CACHE/sys.argv[1])",batch)
        python("-m","forward.run","--consensus",consensus)
        python("-m","cashroa.replay","--batch",batch)
        local=ROOT/"cashroa/output"/batch/"study.json"
        study=work/"cashroa/output"/batch/"study.json"
        if local.exists() and local.read_bytes()!=study.read_bytes():
            raise ValueError("R1 研究报告本机和部署包不一致")
        python("-m","cloud.release","archive")
        art=work/"cloud/artifacts"
        receipt=read(art/"report/audit.json")
        snapshot=art/receipt["snapshotFile"]
        if (receipt["batch"]!=batch or receipt["consensusBatch"]!=consensus or
                receipt["snapshotSha256"]!=release.digest(snapshot) or
                receipt["indexSha256"]!=release.digest(art/"report/index.html") or
                receipt["manifestSha256"]!=release.digest(prices/"manifest.json") or
                receipt["consensusSha256"]!=release.digest(estimates/"manifest.json")):
            raise ValueError("预演产物与源批次不一致")
        with zipfile.ZipFile(snapshot) as z:
            if z.testzip():
                raise ValueError("原始数据归档回读失败")
            count=len(z.namelist())
        save(BUILD/"rehearsal.json",dict(
            mode="offline-cached-inputs",deployed=False,packageSha256=sha,
            compressedBytes=snapshot.stat().st_size,archivedFiles=count,audit=receipt))
    print("私有包本地预演通过",batch,consensus,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--consensus",required=True,help="已核验的 cache/consensus 下的批次名")
    run(parser.parse_args().consensus)
