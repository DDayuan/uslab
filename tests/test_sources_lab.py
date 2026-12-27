import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
import unittest
from feeds import read, digest
from sources_lab.public import HERE, ROOT
from sources_lab.verify import read_gng, money

OUT=HERE/"output"

class ExternalHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d=read(OUT/"audit.json")

    def test_snapshot_vs_trend(self):
        g=self.d["trends"]
        self.assertEqual(len(g),50)
        self.assertEqual(set(Counter(x["t"] for x in g).values()),{2})
        for row in g:
            self.assertFalse(row["pointInTime"])
            self.assertIsNone(row["epsBasis"])
            self.assertLessEqual(datetime.fromisoformat(row["updated"]),datetime.fromisoformat(row["collected"]))
        nv=next(x for x in g if x["t"]=="NVDA" and x["end"]=="2028-01-31")
        self.assertEqual((nv["eps"],nv["ago90"]),(16.65,15.57))
        self.assertIsNone(nv["up30"])
        self.assertIsNone(nv["down30"])
        self.assertIsNone(money("—"))
        self.assertEqual(money("-$0.37"),-.37)

    @unittest.skipUnless((ROOT/"gng-20261217/NVDA.html").exists(),"original GNG capture required")
    def test_reject_future_and_mismatched_issuer(self):
        text=(ROOT/"gng-20261217/NVDA.html").read_text(encoding="utf8")
        with self.assertRaises(ValueError):
            read_gng("NVDA",text,"2025-01-01T00:00:00+00:00")
        with self.assertRaises(ValueError):
            read_gng("TSLA",text,"2026-12-17T00:00:00+00:00")
        with self.assertRaises(ValueError):
            read_gng("NVDA",text.replace("90 days ago","85 days ago"),"2026-12-17T00:00:00+00:00")

    def test_separate_labels_and_reconcile(self):
        self.assertEqual(len(self.d["xia"]),69)
        self.assertTrue(all("sourceDay" not in x and "endDate" in x for x in self.d["xia"]))
        self.assertTrue(all("sourceDay" in x and "endDate" not in x for x in self.d["speb"]))
        self.assertTrue(all(x["pointInTime"] is False for k in ("xia","speb") for x in self.d[k]))
        self.assertEqual(self.d["audit"]["same"],{"同库一致":424,"缺对照":2,"不一致":2})
        with (OUT/"speb.csv").open(encoding="utf-8-sig") as f:
            examples=[r for r in csv.DictReader(f) if r["comparison"]!="同库一致"]
        self.assertEqual(Counter(r["t"] for r in examples),{"LRCX":2,"ORCL":2})

    def test_annual_metrics(self):
        t=self.d["evidence"]["tesla"]
        self.assertEqual(len(t),4)
        self.assertTrue(all(v["fy"]==2026 for v in t))
        self.assertEqual([v["fields"]["adjusted"]["mean"] for v in t],[2.03,1.87,2.08,1.69])
        self.assertEqual([v["fields"]["gaap"]["inputs"] for v in t],[19,20,23,23])
        self.assertEqual(t[-1]["fields"]["fcf"]["mean"],-9717)
        x=self.d["comparison"]
        self.assertTrue(all(d["sec"]==d["brief"] for d in x[:3]))
        self.assertAlmostEqual(x[3]["sec"],19373700/215938)
        self.assertEqual(x[3]["brief"],88.33)

    def test_pinned_files(self):
        m=read(OUT/"manifest.json")
        for folder,key in [(HERE.parent,"files"),(OUT,"outputs")]:
            for name,h in m[key].items():
                self.assertEqual(digest((folder/name).read_bytes()),h,name)
        for table in self.d["stats"]:
            self.assertEqual(m["inputs"][table["filename"]]["sha256"],table["sha256"])
