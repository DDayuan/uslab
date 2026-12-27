import unittest
from tech.plan import windows,size
from tech.server import option_example,POINTER
from tech.market import CACHE,UNIVERSE
from tech.value import rank_values,multiples
from tech.facts import valuation
from feeds import read


class MonthEnd(unittest.TestCase):
    def test_funding_and_missed_window(self):
        req={"funded":True}
        sched,ready=windows("2026-12-14",req,1)
        self.assertFalse(ready)
        self.assertEqual([r["trade"] for r in sched],["2027-01-04","2027-02-01","2027-03-01"])
        self.assertFalse(windows("2026-12-31",{},1)[1])
        self.assertTrue(windows("2026-12-31",req,1)[1])
        self.assertFalse(windows("2026-12-31",req,2)[1])
        self.assertEqual(windows("2027-01-04",req,1)[0][0]["review"],"2027-01-29")
        self.assertEqual(windows("2026-12-31",dict(funding="2027-01-06"),1)[0][0]["trade"],"2027-02-01")
        with self.assertRaises(ValueError):windows("2026-12-14",dict(funding="2026-12-20"),1)

    def test_percentiles_exclude_invalid_and_handle_ties(self):
        rows=rank_values(dict(a=dict(pe=10,ps=6,pb=8),b=dict(pe=20,ps=3,pb=8),
                              c=dict(pe=-2,ps=1,pb=2),d=dict(pe=5,ps=2)))
        self.assertEqual(set(rows),{"a","b"})
        self.assertAlmostEqual(rows["a"]["mix"],60)
        self.assertEqual(rows["b"]["mix"],40)
        self.assertEqual(rows["b"]["pb"],50)
        self.assertEqual(rows["a"]["noBook"],62.5)

    def test_split_and_price(self):
        fy=dict(filed="2024-01-31",form="10-K",end="2023-12-31",epsYtd=(1,1),url="ref")
        self.assertIsNone(valuation([fy],"2024-02-28",55,["2024-02-01"]))
        x=multiples(dict(shares=8,ttmSales=200,book=-3,ttmCfo=12,ttmCapex=14),dict(pe=11),50)
        self.assertEqual(x["ps"],2)
        self.assertNotIn("pb",x)
        self.assertLess(x["fcfYield"],0)

    @unittest.skipUnless(POINTER.exists(),"先更新")
    def test_current_constraints(self):
        r=read(CACHE/read(POINTER)["id"]/"research.json")
        p=size(r,{})
        self.assertFalse(p["ready"])
        self.assertEqual(p["availableNow"],0)
        self.assertLessEqual(p["target"],.18*p["nav"])
        self.assertTrue(all(r["assets"][t]["focus"]<=.25 for t in UNIVERSE))
        self.assertLessEqual(sum(r["assets"][t]["focus"] for t in UNIVERSE),1.000001)
        self.assertEqual(r["coverage"]["latest"],sum(bool(r["assets"][t]["points"]) for t in UNIVERSE))
        if r["id"]=="20261215T144326-focus":
            a=r["assets"]
            self.assertEqual(r["coverage"]["latest"],19)
            self.assertAlmostEqual(a["GOOGL"]["multiples"]["fcf"],19747000000)
            self.assertAlmostEqual(a["NVDA"]["multiples"]["fcf"],148723000000)
            self.assertAlmostEqual(a["TSLA"]["multiples"]["fcf"],3303000000)
            self.assertEqual(p["lines"]["TSLA"]["target"],0)
            self.assertEqual(p["target"],2555.23)
            self.assertEqual(p["buy"],1277.58)
            self.assertEqual(size(r,dict(style="weight"))["lines"]["NVDA"]["target"],0)

    def test_example_premiums(self):
        x=option_example()
        if x is None:self.skipTest("无留档报价")
        self.assertEqual(x["spot"],377.72)
        self.assertAlmostEqual(100*x["low"][1],8330)
        self.assertAlmostEqual(100*(x["low"][1]-x["high"][0]),3355)
