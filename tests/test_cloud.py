"""No external requests, repository writes or scheduled jobs in these checks."""
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from cloud import package,release


@contextmanager
def fixture():
    with TemporaryDirectory(dir=package.ROOT/"cloud") as temp:
        root=Path(temp).resolve()
        for name in package.FIXED:
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            if name=="forward/template.html":
                p.write_text("<html>fixture</html>",encoding="utf-8")
            elif name=="forward/run.py":
                p.write_text("from tech.server import state\n",encoding="utf-8")
            else:
                shutil.copyfile(package.ROOT/name,p)
        yield root


class PrivateResearch(unittest.TestCase):
    def test_schedule_respects_holiday_and_dst(self):
        def status(day,scheduled=True):
            return release.session_due(scheduled,datetime.fromisoformat(day).replace(tzinfo=release.ET))
        self.assertEqual(status("2026-12-25T18:37"),("2026-12-24",False))
        self.assertEqual(status("2026-12-25T18:37",False),("2026-12-24",True))
        self.assertEqual(status("2026-07-09T18:37"),("2026-07-09",True))
        self.assertEqual(status("2026-12-15T18:37"),("2026-12-15",True))
        self.assertEqual(status("2026-12-16T00:45"),("2026-12-15",True))
        with self.assertRaises(ValueError):
            status("2026-12-15T12:00")

    def test_workflow_restrictions_and_sequence(self):
        y=(package.ROOT/".github/workflows/research.yml").read_text(encoding="utf-8")
        for token in ("workflow_dispatch:", "37 18 * * 1-5", "America/New_York",
                      "permissions:\n  contents: read", "github.event.repository.private != true",
                      "persist-credentials: false", "retention-days: 2", "retention-days: 14",
                      'python-version: "3.13"', "if: failure()"):
            self.assertIn(token,y)
        self.assertNotIn("write",y)
        steps=[y.index(s) for s in ("github.event.repository.private","actions/checkout@",
                                    "python -m cloud.release check","python -m tech.server update",
                                    "python -m forward.run","python -m cloud.release archive",
                                    "actions/upload-artifact@")]
        self.assertEqual(steps,sorted(steps))
        versions=re.findall(r"uses: actions/[\w-]+@(\S+)",y)
        self.assertEqual(len(versions),4)
        self.assertTrue(all(re.fullmatch(r"[a-f0-9]{40}",v) for v in versions))

    def test_whitelist_cli_and_hashes(self):
        with fixture() as root:
            for name in ("cache/local.json",".env","tech/plan.py","app.py","forward/output/index.html",
                         "user.csv","tech/web/ui.js","portfolio.py","forward/inputs/notes.txt"):
                path=root/name
                path.parent.mkdir(exist_ok=True,parents=True)
                path.write_bytes(b"DO NOT PUBLISH")
            z=root/"build/dist.zip"
            self.assertEqual(package.build(z,root),package.build(z,root))
            work=root/"extracted"
            with zipfile.ZipFile(z) as archive:
                self.assertNotIn(b"DO NOT PUBLISH",b"".join(archive.read(k) for k in archive.namelist()))
                self.assertNotIn(b"2026-12-31",archive.read("tech/strategy.py"))
                self.assertNotIn(b'("GOOGL",.15)',archive.read("tech/strategy.py"))
                self.assertNotIn(b"import Handler",archive.read("tech/server.py"))
                self.assertNotIn("tech/plan.py",archive.namelist())
                archive.extractall(work)
            hashes=release.verify_bundle(work)
            self.assertEqual(hashes["requirements.lock"],hashlib.sha256((work/"requirements.lock").read_bytes()).hexdigest())
            proc=subprocess.run([sys.executable,"-X","utf8","-c",
                                 "from tech.server import publish,state,signature; assert len(signature())==64"],
                                cwd=work,capture_output=True,text=True,encoding="utf-8")
            self.assertEqual(proc.returncode,0,proc.stderr)
            (work/"forward/run.py").write_text("pass",encoding="utf-8")
            with self.assertRaises(ValueError):
                release.verify_bundle(work)

    def test_forbidden_and_incomplete_distribution(self):
        with fixture() as root:
            (root/"forward/inputs/holdings.json").write_text("{}",encoding="utf-8")
            with self.assertRaises(ValueError):
                package.bundle(root)
        with fixture() as root:
            (root/"forward/template.html").rename(root/"forward/test.html")
            with self.assertRaises(ValueError):
                package.bundle(root)

    def test_archive_rejects_stale_and_excludes_other_files(self):
        day="2026-12-15"
        tag="20261216T002545-unit"
        market={"session":day,"id":tag,"files":{"source.json":{}}}
        state={"valid":True,"sources":market,"expected":day,"report":{"id":tag,"code":"unit"}}
        with fixture() as root:
            prices=root/"cache/tech"/tag
            estimates=root/"cache/consensus/20261216T002610"
            page=root/"forward/output/index.html"
            for folder in (prices,estimates,page.parent):
                folder.mkdir(parents=True)
            for path in (prices.parent/"current.json",prices/"models.json",prices/"research.json",
                         prices/"source.json",prices/"private.json",prices/"manifest.json",
                         estimates/"manifest.json",estimates/"AAPL.html",page.parent/"local.log"):
                path.write_text("{}",encoding="utf-8")
            with patch.object(release,"ROOT",root),patch.object(release,"verify_bundle",return_value={}), \
                 patch("tech.server.state",return_value=state),patch.object(release,"log"), \
                 patch("tech.market.sources",return_value=[("source.json","url")]), \
                 patch("forward.run.report_csv",return_value="fixture"), \
                 patch("forward.run.validate"), \
                 patch("forward.consensus.load",return_value={"AAPL":{}}):
                payload={"id":tag,"day":day,"consensus":estimates.name,"rows":[{"t":"AAPL"}]}
                report=page.parent/"report.json"
                report.write_text(json.dumps(payload),encoding="utf-8")
                ready={"id":tag,"sha256":hashlib.sha256(day.encode()).hexdigest(),"report":release.digest(report)}
                (page.parent/"ready.json").write_text(json.dumps(ready),encoding="utf-8")
                (page.parent/"forecast.csv").write_bytes("fixture".encode("utf-8-sig"))
                page.write_text("2026-12-14",encoding="utf-8")
                with self.assertRaises(ValueError):
                    release.archive()
                page.write_text(day,encoding="utf-8")
                (page.parent/"forecast.csv").write_text("invalid",encoding="utf-8")
                with self.assertRaises(ValueError):
                    release.archive()
                (page.parent/"forecast.csv").write_bytes("fixture".encode("utf-8-sig"))
                release.archive()
            base=root/"cloud/artifacts"
            record=json.loads((base/"report/audit.json").read_text(encoding="utf-8"))
            self.assertEqual(record["session"],day)
            self.assertEqual(record["snapshotSha256"],release.digest(base/record["snapshotFile"]))
            self.assertFalse((base/"report/local.log").exists())
            self.assertEqual(record["outputsSha256"]["forecast.csv"],release.digest(base/"report/forecast.csv"))
            with zipfile.ZipFile(base/record["snapshotFile"]) as z:
                self.assertIn(f"cache/tech/{tag}/source.json",z.namelist())
                self.assertNotIn(f"cache/tech/{tag}/private.json",z.namelist())
                self.assertIn("cache/consensus/20261216T002610/AAPL.html",z.namelist())

    @unittest.skipUnless((package.ROOT/"forward/run.py").exists() and
                         (package.ROOT/"forward/template.html").exists(),"待前瞻源码就绪")
    def test_complete_source_distribution(self):
        entries=package.bundle()
        hashes=json.loads(entries[package.MANIFEST])
        self.assertEqual(set(entries)-{package.MANIFEST},set(hashes))
        self.assertTrue(all(hashlib.sha256(entries[n]).hexdigest()==h for n,h in hashes.items()))
