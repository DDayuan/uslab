"""Run from uslab with python -m unittest discover -s tests -v."""
from datetime import datetime
from unittest.mock import patch
import unittest
import numpy as np
import pandas as pd

from feeds import CACHE, NAMES, read, verify
from sessions import completed, review_dates, next_session
from audit import audit, checked, prices
from research import build, replay, weights, rank, factors, walk
from portfolio import resolve, plan
import app


class Calendar(unittest.TestCase):
    def test_regular_close_winter_and_summer(self):
        for clock,day in [("2026-12-15T20:59:59+00:00","2026-12-14"),
                          ("2026-12-15T21:00:00+00:00","2026-12-15"),
                          ("2026-08-18T20:00:00+00:00","2026-08-18")]:
            self.assertEqual(completed(datetime.fromisoformat(clock)), day)

    def test_early_close_and_holiday(self):
        self.assertEqual(completed(datetime.fromisoformat("2026-11-27T17:59:00+00:00")), "2026-11-25")
        self.assertEqual(completed(datetime.fromisoformat("2026-11-27T18:00:00+00:00")), "2026-11-27")
        self.assertEqual(next_session("2026-12-31"),"2027-01-04")
        self.assertEqual(review_dates("2026-12-14")[0],"2026-12-31")


class Gates(unittest.TestCase):
    def test_missing_duplicate_nan_and_bad_price_fail(self):
        ix=pd.date_range("2025-01-01",periods=2)
        for data in [pd.DataFrame([1],index=ix[:1]),pd.DataFrame([1,1],index=[ix[0]]*2),
                     pd.DataFrame([np.nan,1],index=ix),pd.DataFrame([1,0],index=ix)]:
            with self.assertRaises(ValueError):
                checked(data,ix,"unit")

    def test_chinese_and_class_mismatch(self):
        self.assertEqual(resolve("我想买一些谷歌股票"),"GOOGL")
        self.assertEqual(resolve("微软呢"),"MSFT")
        self.assertEqual(resolve("SPY"),"SPY")
        for query in ("GOOG","谷歌C类","特斯拉","苹果和微软"):
            with self.assertRaises(ValueError):
                resolve(query)

    def test_rank_must_pass_every_filter(self):
        f = np.ones((8,5))
        f[:3,0]=[3,2,1.5]
        f[0,2]=-.01
        f[2,1]=0
        self.assertEqual(rank(f),["MSFT","AMZN"])
        self.assertNotIn("GOOGL",rank(f,np.arange(8)[::-1]))

    def test_no_earned_return_on_execution_close(self):
        ix=pd.date_range("2020-01-01",periods=4)
        px=pd.DataFrame(np.repeat([[1.],[10.],[20.],[30.]],9,axis=1),index=ix)
        curve,_=replay(px,{1:[weights([]),weights([])]},cost=0)
        self.assertEqual(curve.spy.iloc[1],1)
        self.assertAlmostEqual(curve.spy.iloc[-1],3)
        self.assertAlmostEqual(curve.rule.iloc[-1],2.8)
        charged,_=replay(px,{1:[weights([]),weights([])]},cost=.005)
        self.assertLess(charged.spy.iloc[-1],3)


@unittest.skipUnless((CACHE/"current.json").exists(),"先更新一批真实数据再做集成测试")
class RealSnapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder=CACHE/read(CACHE/"current.json")["id"]
        cls.data=audit(cls.folder)
        cls.report,cls.logs=build(*cls.data)

    def test_full_raw_replay(self):
        cached=read(self.folder/"research.json")
        self.assertEqual(cached["date"],self.report["date"])
        self.assertEqual(set(self.report["assets"]),set(NAMES))
        for k in ("rule","shadow","spy"):
            self.assertAlmostEqual(cached["perf"][k]["cagr"],self.report["perf"][k]["cagr"])
            self.assertLessEqual(self.report["perf"][k]["highCost"],self.report["perf"][k]["cagr"])

    def test_future_cannot_change_prior_fits(self):
        adj=self.data[0].copy()
        cutoff=adj.index[-220]
        adj.loc[adj.index>cutoff,"GOOGL"] *= 1.4
        logs,trades,_=walk(adj,factors(adj))
        self.assertTrue(all(m["lastOutcome"]<=m["signal"] and 288<=m["rows"]<=480 for m in logs))
        for actual,expected in zip(logs,self.logs):
            if actual["signal"]<=str(cutoff.date()):
                self.assertEqual(actual,expected)
        self.assertNotEqual(logs[-1]["prediction"],self.logs[-1]["prediction"])
        self.assertEqual(str(adj.index[min(trades)].date()),next_session(logs[0]["signal"]))

    def test_tampered_hash(self):
        with patch("feeds.digest",return_value="wrong"):
            with self.assertRaisesRegex(ValueError,"SHA-256"):
                verify(self.folder)

    def test_stale_session(self):
        with patch.object(app,"completed",return_value="2099-01-01"):
            self.assertFalse(app.state()["valid"])

    def test_disagreement_on_latest_day_blocks_even_with_third_feed(self):
        def change(path):
            obj=read(path)
            if path.name.endswith("nasdaq.json"):
                obj["data"]["tradesTable"]["rows"][0]["close"]="$1.00"
            return obj
        with patch("audit.read",side_effect=change):
            with self.assertRaisesRegex(ValueError,"最新收盘"):
                prices(self.folder,"GOOGL",self.data[0].index)

    def test_liquidity_wins(self):
        for params in ({},{"horizon":"short","risk":30},{"horizon":"long","risk":0}):
            result=plan(self.report,params)
            self.assertEqual((result["add"],result["cash"]),(0,100000))
            self.assertTrue(result["blocked"])

    def test_long_budget_and_existing(self):
        for risk in [5,10,15,20,30]:
            req=dict(budget=100000,horizon="long",risk=risk,held={"SPY":3000})
            result=plan(self.report,req)
            self.assertGreater(result["add"],0)
            self.assertLessEqual(result["stress"],1000*risk)
            self.assertAlmostEqual(result["cash"]+result["add"]+3000,100000)
            self.assertLessEqual(result["first"]*3,result["add"]+.01)
            self.assertAlmostEqual(result["lines"]["SPY"]["target"]-3000,result["lines"]["SPY"]["gap"])
            self.assertEqual(plan(self.report,dict(req,held={"SPY":90000}))["add"],0)

    def test_bad_inputs(self):
        for inp in ({"budget":-1},{"budget":float("nan")},{"risk":99},{"held":{"SPY":120000}},
                    {"held":{"GOOG":100}},{"held":{"SPY":-1}}):
            with self.assertRaises(ValueError):
                plan(self.report,inp)

    def test_missing_sec_does_not_reallocate(self):
        import copy
        sample=copy.deepcopy(self.report)
        sample["model"]["rule"]=["GOOGL"]
        sample["assets"]["GOOGL"]["filing"]=None
        p=plan(sample,dict(horizon="long",risk=20))
        self.assertEqual(p["lines"]["GOOGL"]["gap"],0)
        self.assertEqual(p["lines"]["SPY"]["gap"],p["add"])
