"""Independent holdings replay, accounting identities and time-order regression."""
import unittest
import pandas as pd
import numpy as np
from feeds import read
from tech.market import CACHE
from sessions import next_session,calendar
from audit import prices
from cashroa.replay import research,portfolio,GOAL,TICKERS
from cashroa.filings import panel

FOLDER=CACHE/"20261216T002545-retry"

class Rules(unittest.TestCase):
    def test_no_same_day_data(self):
        dates=["2026-12-01","2026-12-14","2026-12-15"]
        records=[dict(filed=d,end=d,t="X",ratio=i,accession=d) for i,d in enumerate(dates)]
        self.assertEqual(panel({"X":records},"2026-12-14")[0]["ratio"],0)
        self.assertEqual(panel({"X":records},"2026-12-15")[0]["ratio"],1)
        with self.assertRaises(ValueError):panel({"X":[records[-1]]},"2026-12-15")

    def test_boundary_ties(self):
        tied=[dict(t=str(i),ratio=value) for i,value in enumerate([8,6,5,4,3,3,2])]
        w=portfolio(tied,5)
        self.assertAlmostEqual(sum(w.values()),1)
        self.assertAlmostEqual(w["4"],.1)
        self.assertAlmostEqual(w["5"],.1)

@unittest.skipUnless((FOLDER/"manifest.json").exists(),"local verified batch required")
class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r,cls.book,cls.daily=research(FOLDER)
    def test_periods(self):
        self.assertEqual(len(self.book),57*25)
        for item in self.book:
            self.assertLess(item["filed"],item["signal"])
            self.assertEqual(next_session(item["signal"]),item["trade"])
            self.assertAlmostEqual(item["cfo"]/item["assets"],item["ratio"])
            if "annualUrl" in item:
                self.assertLessEqual(item["annualFiled"],item["filed"])
                self.assertEqual(item["cfo"],item["fyCash"]+item["current"]-item["prior"])
        self.assertEqual(self.r["rows"][0]["cfo"],89675000000)
        self.assertEqual(self.r["rows"][1]["cfo"],158863000000)
        self.assertEqual(self.r["execution"],"2027-01-04")
    def test_independent_share_accounting(self):
        ix=calendar().sessions_in_range("2022-03-07",self.r["day"])
        prices_by_t={t:prices(FOLDER,t,ix)[0] for t in TICKERS}
        # Recreate daily returns using an independent ledger of fund units.
        schedule={e["day"]:e["names"] for e in self.r["ledger"]}
        for case in ("top5","top5_floor","top5_fit"):
            shares={}
            cash=1.
            peak=1.
            daily=[]
            for day in self.daily.index:
                total=cash+sum(q*prices_by_t[t].at[day] for t,q in shares.items())
                peak=max(total,peak)
                names=schedule.get(str(day.date()))
                if names:
                    self.assertEqual(len(names),5)
                    target={"top5":total,"top5_fit":total*self.r["calibration"],
                            "top5_floor":max(0.,total-peak*(1-GOAL))}[case]
                    shares={t:target/len(names)/prices_by_t[t].at[day] for t in names}
                    cash=total-target
                daily.append(total)
            np.testing.assert_allclose(self.daily[case].values,daily,rtol=1e-11)
        spy=prices_by_t["SPY"].loc[self.daily.index]
        np.testing.assert_allclose(spy/spy.iloc[0],self.daily.spy,rtol=1e-11)
    def test_comparison(self):
        self.assertEqual(len(self.r["windows"]),45)
        self.assertEqual(sum(w["top5"]>w["wait"] for w in self.r["windows"]),27)
        self.assertAlmostEqual(self.r["metrics"]["train"]["top5_fit"]["dd"],GOAL)
        m=self.r["metrics"]["holdout"]
        self.assertGreater(m["top5"]["dd"],GOAL)
        self.assertLess(m["top5"]["gain"],m["spy"]["gain"])
        self.assertLess(m["top5_floor"]["gain"],m["pool_floor"]["gain"])
        self.assertEqual(m["top5_floor"]["start"],"2025-01-02")
        self.assertEqual(set(self.r["holdings"]),{"MU","NVDA","ADBE","AAPL","LRCX"})
