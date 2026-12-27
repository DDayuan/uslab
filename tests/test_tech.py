"""Dollar-only tech model and allocation checks."""
import unittest
from unittest.mock import patch
import numpy as np
from tech.strategy import market,walk,build,simulate,budget_ratio,cluster,screen
from tech.facts import asof
from tech.plan import size
from tech.server import POINTER,state
from tech.market import CACHE,UNIVERSE
from feeds import read
from research import factors


@unittest.skipUnless(POINTER.exists(),"先运行 python -m tech.server update")
class TechUSD(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=CACHE/read(POINTER)["id"]
        cls.r=read(cls.folder/"research.json")
        cls.adj,cls.fx,cls.ref,cls.st,cls.facts=market(cls.folder)

    def test_reported_versus_visible(self):
        for t,rows in self.facts.items():
            for row in rows[-5:]:
                out=asof(rows,row["filed"])
                if out:self.assertLess(out["filed"],row["filed"])

    def test_unknown_basic_facts_not_bought(self):
        for t in UNIVERSE:
            a=self.r["assets"][t]
            if a["weight"]:
                self.assertGreater(a["growth"],0)
                self.assertGreaterEqual(a["margin"],.1)
                self.assertLessEqual(a["vol"],.7)
                self.assertLess(a["sec"]["filed"],self.r["date"])
            if not a["sec"]:self.assertFalse(a["weight"])

    def test_caps(self):
        a=self.r["assets"]
        for t in UNIVERSE:
            self.assertLessEqual(a[t]["basic"],.150001)
            self.assertLessEqual(a[t]["tilt"],.300001)
        for g in set(map(cluster,UNIVERSE)):
            names=[t for t in UNIVERSE if cluster(t)==g]
            self.assertLessEqual(sum(a[t]["basic"] for t in names),.40001)
            self.assertLessEqual(sum(a[t]["tilt"] for t in names),.45001)

    def test_usd_no_fx_in_returns(self):
        with patch("tech.strategy.market",return_value=(self.adj,self.fx*3,self.ref,self.st,self.facts)):
            r,log=build(self.folder)
        self.assertEqual(r["stats"],self.r["stats"])
        for m in log:self.assertLessEqual(m["lastOutcome"],m["date"])

    def test_signal_not_influenced_by_future(self):
        a=self.adj
        k=len(a)-252
        b=a.copy()
        b.iloc[k+1:,1:]*=1.7
        expected=screen(a,factors(a),self.facts,k)[3]
        other=screen(b,factors(b),self.facts,k)[3]
        np.testing.assert_allclose(expected,other)

    def test_usd_entry(self):
        p=size(self.r,{})
        self.assertAlmostEqual(p["nav"],100000/self.r["fx"]["rate"],delta=.011)
        self.assertLessEqual(p["target"],.30*p["nav"]+.001)
        self.assertLessEqual(p["buy"]*2,p["target"]+.001)
        self.assertAlmostEqual(p["cash"]+p["target"],p["nav"])
        self.assertLessEqual(p["shocks"][2]["dd"],.18+.0001)
        self.assertFalse("SPY" in p["lines"])

    def test_actual_cash_override_and_whole_shares(self):
        p=size(self.r,dict(nav=15567.89,phase=3))
        self.assertEqual(p["nav"],15567.89)
        self.assertEqual(p["target"],p["buy"])
        for t,row in p["lines"].items():
            price=self.r["assets"][t]["close"]*1.003
            self.assertLessEqual(row["whole"]*price,row["buy"])
            self.assertLess(row["buy"],(row["whole"]+1)*price)

    def test_limits_and_peak(self):
        self.assertAlmostEqual(budget_ratio(.0,.60),.30)
        self.assertEqual(budget_ratio(.18,.60),0.)
        self.assertAlmostEqual(budget_ratio(.1,.60),.08/.9/.6)
        p=size(self.r,dict(nav=8200,peak=10000))
        self.assertEqual(p["buy"],0)
        self.assertLessEqual(size(self.r,dict(nav=10000,protected=9900))["target"],100.001)
        self.assertLessEqual(size(self.r,dict(nav=10000,mode="reserve"))["target"],1800.001)
        self.assertEqual(size(self.r,dict(nav=10000,held={"AAPL":6000}))["buy"],0)
        for req in (dict(nav=-2),dict(peak=1),dict(held={"JPM":20}),dict(nav=float("nan"))):
            with self.assertRaises(ValueError):size(self.r,req)

    def test_stale_disabled(self):
        with patch("tech.server.completed",return_value="2099-10-14"):
            self.assertFalse(state()["valid"])
