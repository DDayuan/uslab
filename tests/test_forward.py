"""Targeted tests against authenticated input files. Never download during a test."""
import unittest
from datetime import date
from pathlib import Path
import tempfile
import shutil
import json

import pandas as pd
from audit import prices
from forward.model import GUIDES, REVIEWED, forecast,verify_row,DECISIONS
from forward.actuals import actuals
from forward.consensus import load,parse
from forward.run import report_csv
from feeds import ROOT,read
from sessions import calendar
from tech.market import CACHE,UNIVERSE
from copy import deepcopy
import ast

BATCH=CACHE/"20261216T002545-retry"
CONS=CACHE.parent/"consensus"/"20261216T002610"
DAY="2026-12-15"


class Contracts(unittest.TestCase):
    def test_sources(self):
        self.assertEqual(set(UNIVERSE),set(GUIDES))
        self.assertEqual(set(REVIEWED),set(GUIDES))
        for row in GUIDES.values():
            self.assertTrue(row["url"].startswith("https://"))
            self.assertNotIn("break",row)
            self.assertTrue(row["driver"] and row["guide"] and row["referenceFY"])
            if row.get("salesLow") is not None:
                self.assertTrue(0<row["salesLow"]<=row["salesHigh"])
                self.assertNotEqual(bool(row.get("salesYear")),bool(row.get("salesQuarter")))

    def test_policy_no_unreviewed_parameters(self):
        tree=ast.parse((ROOT/"forward/model.py").read_text(encoding="utf8"))
        # A new financial literal requires changing this review gate explicitly.
        constants=[n.value for n in ast.walk(tree) if isinstance(n,ast.Constant)
                   and type(n.value) in (float,int) and n.value not in (0,1,2,3)]
        self.assertEqual(constants,[.20])
        for n in ast.walk(tree):
            if isinstance(n,ast.Call):
                self.assertNotIn(getattr(n.func,"id",getattr(n.func,"attr","")),("clip","min","max","round"))
        self.assertNotIn("allocate",[x.name for x in tree.body if isinstance(x,ast.FunctionDef)])

@unittest.skipUnless((BATCH/"research.json").exists() and CONS.exists(),"需要已留档的 12 月 15 日批次")
class Historical(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cons=load(CONS,DAY)
        cls.report=read(BATCH/"research.json")
        cls.actual={t:actuals(BATCH,t,DAY) for t in UNIVERSE}
        cls.by={t:forecast(t,cls.report["assets"][t],cls.cons[t],cls.actual[t],DAY) for t in UNIVERSE}
        cls.rows=list(cls.by.values())

    def test_annual_bridge_separate(self):
        self.assertEqual(self.by["NVDA"]["span"],[293.681+126.1,293.681+133.9])
        self.assertEqual(self.by["NVDA"]["years"][0]["sales"],423.22)
        self.assertEqual(self.by["ADBE"]["span"],[27.9,28.1])
        self.assertEqual(self.by["ADBE"]["years"][0]["sales"],28.03)
        self.assertIsNone(self.by["MSFT"]["span"])
        self.assertIsNone(self.by["MU"]["span"])
        self.assertEqual(sum(bool(x["span"]) for x in self.rows),12)

    def test_source_freshness(self):
        data=(CONS/"NVDA.html").read_text(encoding="utf8")
        for t,day in (("NVDA","2026-12-12"),("TSLA",DAY)):
            with self.assertRaises(ValueError):parse(data,t,day)
        x=forecast("MU",self.report["assets"]["MU"],self.cons["MU"],self.actual["MU"],"2026-12-17")
        self.assertIn("待重核",x["guidanceCheck"])
        changed=dict(self.actual["NVDA"],filingEnd="2026-11-30")
        x=forecast("NVDA",self.report["assets"]["NVDA"],self.cons["NVDA"],changed,DAY)
        self.assertIsNone(x["span"])
        self.assertEqual(x["years"][1]["sales"],725.82)

    def test_no_cap_for_any_symbol(self):
        for t,c in self.cons.items():
            for g in (-.85,-.18,0,.36,.40,.70,.715,1.05,4.1):
                src=dict(c,next=c["sales"]*(1+g))
                r=forecast(t,self.report["assets"][t],src,self.actual[t],DAY)
                self.assertTrue(verify_row(r,src,DAY))
                self.assertAlmostEqual(r["nextGrowth"],g)
                self.assertEqual(r["years"][1]["sales"],src["next"])
                self.assertEqual(r["decisions"],dict.fromkeys(DECISIONS))
            hist=dict(c,history=[5,20,80,320])
            self.assertEqual(forecast(t,self.report["assets"][t],hist,self.actual[t],DAY)["years"],self.by[t]["years"])

    def test_missing_is_not_zero(self):
        t="NVDA"
        c=dict(self.cons[t],next=None,nextEps=None,net=None)
        r=forecast(t,self.report["assets"][t],c,self.actual[t],DAY)
        self.assertTrue(verify_row(r,c,DAY))
        self.assertIsNone(r["nextGrowth"])
        self.assertIsNone(r["years"][1]["sales"])
        self.assertIsNone(r["years"][0]["net"])
        self.assertLess(self.by["GOOGL"]["years"][0]["fcf"],0)

    def test_public_data_to_output(self):
        data=(CONS/"NVDA.html").read_text(encoding="utf8")
        self.assertIn("725.82B",data)
        for new,value in [("900.00B",900),("2.60T",2600),("N/A",None)]:
            src=parse(data.replace("725.82B",new),"NVDA",DAY)
            r=forecast("NVDA",self.report["assets"]["NVDA"],src,self.actual["NVDA"],DAY)
            self.assertEqual(r["years"][1]["sales"],value)
        c=self.cons["NVDA"]
        self.assertEqual((c["next"],c["nextEps"],c["targets"]["median"]),(725.82,16.62,230))
        self.assertAlmostEqual(self.by["NVDA"]["nextGrowth"],.71499456547)
        self.assertGreater(self.by["NVDA"]["historyCagr"],1)
        self.assertEqual(len(report_csv(dict(day=DAY,version="F2",rows=self.rows)).splitlines()),76)
        for r in self.rows:
            self.assertTrue(verify_row(r,self.cons[r["t"]],DAY))
            self.assertTrue(all(v is None for k,v in r["years"][2].items() if k!="fy"))

    def test_reject_silent_overrides(self):
        for field,value in [("nextGrowth",.36),("rank",1),("allocation",.3),("entry",142.83)]:
            r=deepcopy(self.by["NVDA"])
            r[field]=value
            with self.assertRaises(ValueError):verify_row(r,self.cons["NVDA"],DAY)
        for key in DECISIONS:
            r=deepcopy(self.by["NVDA"])
            r["decisions"][key]=0
            with self.assertRaises(ValueError):verify_row(r,self.cons["NVDA"],DAY)
        r=deepcopy(self.by["NVDA"])
        r["years"][2]["net"]=0
        with self.assertRaises(ValueError):verify_row(r,self.cons["NVDA"],DAY)
    def test_latest_crosscheck_must_have_two_feeds(self):
        ix=calendar().sessions_in_range("2022-01-03",DAY)[-1200:]
        _,verified=prices(BATCH,"NVDA",ix)
        self.assertIsNone(verified["nasdaq"])
        self.assertAlmostEqual(verified["alternate"],119.22)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            for name in ("NVDA.nasdaq.json","NVDA.yahoo.json"):shutil.copyfile(BATCH/name,p/name)
            with self.assertRaises(ValueError):prices(p,"NVDA",ix)
            bad=read(BATCH/"NVDA.check.json")
            max(bad["data"],key=lambda x:x["t"])["c"]+=.04
            (p/"NVDA.check.json").write_text(json.dumps(bad),encoding="utf8")
            with self.assertRaises(ValueError):prices(p,"NVDA",ix)
