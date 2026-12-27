"""Build an offline, account-free distribution from an explicit set of sources."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import tempfile
import zipfile
from hashlib import sha256

ROOT=Path(__file__).resolve().parents[1]
FIXED=(
    ".github/workflows/research.yml", "cloud/__init__.py", "cloud/release.py",
    "cloud/README.md", "cloud/.gitignore", "requirements.lock", "audit.py",
    "feeds.py", "research.py", "sessions.py", "tech/__init__.py", "tech/facts.py",
    "tech/strategy.py", "tech/server.py", "tech/market.py", "tech/value.py",
    "forward/run.py", "forward/template.html", "forward/model.py", "forward/consensus.py",
    "forward/inputs/chips.json", "forward/inputs/platforms.json",
    "forward/inputs/software.json",
    "cashroa/__init__.py","cashroa/filings.py","cashroa/replay.py",
    "cashroa/PROTOCOL.md","cashroa/template.html",
)
PATTERNS=("forward/*.py", "forward/inputs/*.json")
MANIFEST="cloud/bundle.json"


def cli(source):
    """Retain the same publication, validation and hashing routines as the desktop."""
    functions={"signature","publish","state"}
    nodes=[n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name in functions]
    if {n.name for n in nodes}!=functions:
        raise ValueError("tech.server 接口变更，检查发布流程")
    sections=[ast.get_source_segment(source,n) for n in nodes]
    return '''"""Research CLI only. No local web endpoint or personal account module."""
import sys
from pathlib import Path
from threading import Lock
from feeds import read, save, digest, now, ROOT
from sessions import completed
from tech.market import CACHE, collect, verify
from tech.strategy import build

BASE=Path(__file__).resolve().parent
POINTER=CACHE/"current.json"
FAIL=CACHE/"failure.json"
busy=Lock()

def option_example():
    return None

''' + "\n\n\n".join(sections) + '''

if __name__=="__main__":
    if sys.argv[1:]!=["update"]:
        raise SystemExit("Expected python -m tech.server update")
    try:
        publish(collect())
    except Exception:
        save(FAIL,{"at":now().isoformat(),"error":"Update failed"})
        raise
'''


def neutral_strategy(source):
    # The same column layout is needed for the legacy benchmark comparison.
    start=source.index("    # The two names and budgets are discretionary.")
    end=source.index("    return x,reasons,picks,w",start)
    out=source[:start]+'    x["focus"]=w\n'+source[end:]
    out,n=re.subn(r'(?m)^EARLIEST="[^"]*"$','EARLIEST="2000-01-01"',out)
    if n!=1 or '("GOOGL",.15)' in out or '("NVDA",.10)' in out:
        raise ValueError("未清除本地策略偏好")
    return out


def bundle(root=ROOT):
    root=root.resolve()
    wanted=set(FIXED)
    for pattern in PATTERNS:
        wanted.update(p.relative_to(root).as_posix() for p in root.glob(pattern))
    files={".gitignore":b"/cache/\n/forward/output/\n/.venv/\n__pycache__/\n.env*\n*.log\n"}
    for name in sorted(wanted):
        source=root/name
        if not source.is_file() or source.resolve()!=source or source.is_symlink():
            raise ValueError("缺少白名单文件或发现链接 "+name)
        if name.startswith("forward/") and (re.search(r"(?i)(account|private|secret|holding|personal|wallet|credential|budget|portfolio|password)",source.name) or
                                            not re.fullmatch(r"[\w.-]+\.(json|py|html)",source.name)):
            raise ValueError("请检查待分发文件 "+name)
        body=source.read_text(encoding="utf-8")
        if name=="tech/server.py":
            body=cli(body)
        elif name=="tech/strategy.py":
            body=neutral_strategy(body)
        elif name=="forward/run.py":
            body=body.replace('review_dates(max(day,"2026-12-31"),3)','review_dates(day,3)')
        if name.endswith(".py"):
            compile(body,name,"exec")
        if name.endswith(".json"):
            json.loads(body)
        if re.search(r'(?i)[A-Z]:[\\/]+(?:projects|users)[\\/]|100_?000\s*/\s*(?:report|r\.fx)|14,?943\.16|10\s*万(?:元|人民币)',body):
            raise ValueError("疑似本机路径或本地预算 "+name)
        files[name]=body.encode("utf-8")
    files[MANIFEST]=json.dumps({k:sha256(v).hexdigest() for k,v in files.items()},
                               indent=2,sort_keys=True).encode()
    return files


def build(path,root=ROOT):
    files=bundle(root)
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.suffix.lower()!=".zip" or path.is_symlink():
        raise ValueError("目标应为普通 ZIP 文件")
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        tmp=Path(work)/"bundle.zip"
        with zipfile.ZipFile(tmp,"w") as z:
            for name,body in files.items():
                info=zipfile.ZipInfo(name)
                info.create_system=3
                info.external_attr=0o100644<<16
                z.writestr(info,body,compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() or z.namelist()!=list(files) or any(z.read(n)!=v for n,v in files.items()):
                raise ValueError("部署包校验失败")
        os.replace(tmp,path)
    return sha256(path.read_bytes()).hexdigest()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"cloud/build/uslab.zip")
    args=parser.parse_args()
    print(args.output,build(args.output))
