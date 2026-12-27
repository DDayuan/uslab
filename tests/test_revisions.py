import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from feeds import CACHE, digest, read
from revisions.ledger import HERE, snapshot, change, compare, daily, local_day, pin_batch, summarize
from revisions.run import produce

BATCHES=["20261216T002610","20261216T004158868386","20261217T131922096118"]


class Arithmetic(unittest.TestCase):
    def test_midnight(self):
        self.assertEqual(local_day("2026-12-16T00:26:00+00:00"),"2026-12-15")
        with self.assertRaises(ValueError):
            local_day("2026-12-16T00:26:00")

    def test_no_caps_or_wrong_units(self):
        a=dict(year=2027,end="2027-01-31",eps=1,epsBasis="non-GAAP")
        self.assertEqual(change(a,dict(a,eps=21),"eps")["fraction"],20)
        self.assertEqual(change(a,dict(a,eps=-4),"eps")["fraction"],-5)
        self.assertIsNone(change(dict(a,eps=-1),a,"eps")["fraction"])
        self.assertIsNone(change(dict(a,eps=0),a,"eps")["fraction"])
        for b in [dict(a,year=2028),dict(a,end="2027-01-30"),dict(a,epsBasis=None),dict(a,eps=None),None]:
            self.assertIsNone(change(b,a,"eps")["delta"])

    def test_cannot_overwrite(self):
        with TemporaryDirectory() as loc:
            pin_batch(Path(loc),{"id":"x","val":1})
            pin_batch(Path(loc),{"id":"x","val":1})
            with self.assertRaises(ValueError):
                pin_batch(Path(loc),{"id":"x","val":2})


@unittest.skipUnless(all((CACHE/"consensus"/k/"manifest.json").exists() for k in BATCHES),
                     "Requires the original three local batches")
class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=[snapshot(CACHE/"consensus"/k) for k in BATCHES]
        cls.days=daily(cls.raw)

    def test_two_actual_days(self):
        self.assertEqual([d["day"] for d in self.days],["2026-12-15","2026-12-17"])
        self.assertEqual(len(daily(self.raw[:2])),1)
        self.assertEqual(produce(self.raw[:2],[])["windows"],[])
        rows=compare(*self.days)
        self.assertEqual(len(rows),50)
        s=summarize(rows)
        self.assertEqual(s["有变化"],["ANET","META","ORCL"])
        self.assertEqual(s["待核"],["AMAT"])
        self.assertEqual(len(s["未变"]),21)
        for r in rows:
            if r["t"]=="AMAT":
                for k in ("sales","eps"):
                    self.assertIsNone(r[k]["fraction"])
                    self.assertIsNone(r[k]["delta"])
            if r["t"]=="ORCL":
                self.assertEqual(r["eps"]["delta"],-.01 if r["nextFY"] else .01)
        for entry in self.raw:
            self.assertEqual(read(HERE/"archive"/(entry["id"]+".json")),entry)

    def test_rollover_is_not_annual_growth(self):
        base,new=deepcopy(self.days)
        first=new["pages"]["NVDA"]["periods"][1]
        new["pages"]["NVDA"]["periods"]=[first,dict(first,year=2029,end="2029-01-31")]
        a,b=[r for r in compare(base,new) if r["t"]=="NVDA"]
        self.assertEqual(a["sales"]["old"],725.82)
        self.assertEqual(a["sales"]["delta"],0.)
        self.assertIsNone(b["sales"]["delta"])
        self.assertIsNone(b["eps"]["delta"])

    def test_duplicate_or_delayed_versions(self):
        snapshots=deepcopy(self.raw)
        snapshots[1]["pages"]["NVDA"]["periods"][0]["sales"]=123.
        a,b=daily(snapshots)
        self.assertEqual(a["pages"]["NVDA"]["hold"],"同日版本冲突")
        rows=compare(a,b)
        self.assertIn("NVDA",summarize(rows)["待核"])
        a,b=deepcopy(self.days)
        b["pages"]["ORCL"]["updated"]=a["pages"]["ORCL"]["updated"]
        self.assertIn("ORCL",summarize(compare(a,b))["待核"])
        with self.assertRaises(ValueError):
            compare(b,a)

    def test_checksums(self):
        report=read(HERE/"output"/"manifest.json")
        for root,names in [(HERE.parent,"files"),(HERE/"output","outputs")]:
            for f,h in report[names].items():
                self.assertEqual(digest((root/f).read_bytes()),h)
        for batch,h in report["inputs"].items():
            self.assertEqual(digest((CACHE/"consensus"/batch/"manifest.json").read_bytes()),h)
