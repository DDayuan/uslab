"""Point-in-time contracts for the offline four-family research panel."""
import unittest

import numpy as np
import pandas as pd

from sessions import calendar, month_ends
from .factors import BASE
from .signals import REPORTS
from .families import FAMILY_COLS, build_features, own_gap, event_features, peer_return
from .family_inputs import daily_financials, release_windows


class FamilyInputs(unittest.TestCase):
    def setUp(self):
        self.ix = calendar().sessions_in_range("2023-01-03", "2024-04-01")[:300]
        self.ind = pd.Series(["a"] * 6 + ["b"] * 5 + ["c"], index=list("ABCDEFGHIJKL"))
        rng = np.random.default_rng(326)
        c = pd.DataFrame(np.exp(rng.normal(0, .02, (300, 12)).cumsum(0)),
                         index=self.ix, columns=self.ind.index)
        self.p = dict(close=c, open=c*.99, high=c*1.03, low=c*.97, volume=c*10000,
                      volume_unit=c*0+1)
        self.f = {key: c*0+1 for key in REPORTS + ["salesYield"]}

    def test_future_tampering_and_membership(self):
        cols = sum(FAMILY_COLS.values(), [])
        self.assertEqual([len(x) for x in FAMILY_COLS.values()], [14, 9, 2, 3])
        self.assertEqual(len(set(cols)), 28)
        cut = self.ix[247]
        a = build_features({k:v.loc[:cut] for k,v in self.p.items()}, self.ind,
                           {k:v.loc[:cut] for k,v in self.f.items()}, [("A", 187, 189)])
        for v in [*self.p.values(), *self.f.values()]:
            v.iloc[248:] *= 12
        b = build_features(self.p, self.ind, self.f, [("A", 187, 189), ("B", 249, 250)])
        for k in set(cols + REPORTS + list(BASE)):
            pd.testing.assert_frame_equal(a[k], b[k].loc[:cut], check_exact=True)
        for k in ("ivol_60", "idio_ret_60", "frog_id_60"):
            self.assertTrue(a[k].L.isna().all())
        # BASE warms up before the first 60-day eligible peer window.
        self.assertTrue(np.isnan(a["ivol_60"].A.iloc[60]))
        self.assertTrue(np.isfinite(a["ivol_60"].A.iloc[200]))

    def test_filing_day_split_and_revision(self):
        hist = [dict(filed="2023-01-04", end="2022-12-31", accession="A", shares=10,
                     cfo=1, assets=20, capex=3, net=2, sales=12, growth=.1),
                dict(filed="2023-01-10", end="2022-12-31", accession="B", shares=20,
                     cfo=7, assets=20, capex=1, net=8, sales=12)]
        # Archived raw close is expressed in post-split shares even before Jan 9.
        close = pd.Series(5., index=self.ix[:8])
        z = daily_financials(hist, close, {"2023-01-09":2.})
        self.assertTrue(np.isnan(z.at["2023-01-04", "quality"]))
        self.assertEqual(z.at["2023-01-05", "quality"], .05)
        self.assertEqual(z.at["2023-01-06", "earningsYield"], .02)
        self.assertEqual(z.at["2023-01-09", "earningsYield"], .02)
        self.assertEqual(z.at["2023-01-10", "fcfYield"], -.02)
        self.assertEqual(z.at["2023-01-11", "quality"], .35)
        self.assertTrue(np.isnan(z.at["2023-01-11", "growth"]))
        self.assertTrue(np.isnan(z.at["2023-01-11", "earningsYield"]))

    def test_strict_month_end_and_positive_denominators(self):
        y = self.f["earningsYield"]
        i, j, k = month_ends(self.ix)[:3]
        y.iloc[i], y.iloc[j], y.iloc[k] = .1, .2, .05
        y.loc[self.ix[i], "B"] = -1
        y.loc[self.ix[k], "C"] = 0
        g = own_gap(y)
        self.assertTrue(np.isnan(g.A.iloc[j]))
        self.assertAlmostEqual(g.A.iloc[k], 7.5/20-1)
        self.assertTrue(np.isnan(g.B.iloc[k]))
        self.assertTrue(np.isnan(g.C.iloc[k]))
        self.assertAlmostEqual(g.A.iloc[k+1], 10-1)

    def test_early_close_and_event_age(self):
        sch = calendar().schedule.loc[self.ix]
        day = "2023-11-24"
        rec = dict(reportDate=day, filingDate=day, form="8-K", items="9.01, 2.02",
                   acceptanceDateTime=day+"T18:10:00Z", accessionNumber="x")
        windows = release_windows("A", pd.DataFrame([rec]), sch)
        i = self.ix.get_loc(day)
        self.assertEqual(windows, [("A", i-1, i+1)])
        rec["acceptanceDateTime"] = day+"T13:00:00Z"
        self.assertEqual(release_windows("A", pd.DataFrame([rec]), sch), [("A", i-1, i)])
        c = self.p["close"]
        ear, age = event_features(c, self.ind, c.notna(), windows+[("L", i-1, i+1)])
        self.assertTrue(np.isnan(age.A.iloc[i]))
        ret = c.iloc[i+1] / c.iloc[i-1] - 1
        self.assertAlmostEqual(ear.A.iloc[i+1], ret.A-ret.iloc[1:6].mean())
        self.assertEqual(age.A.iloc[i+1], 0)
        self.assertEqual(age.A.iloc[i+61], 60)
        self.assertTrue(np.isnan(age.A.iloc[i+62]))
        self.assertTrue(ear.L.isna().all())
        self.assertEqual(age.L.iloc[i+1], 0)

    def test_peer_exclusion_and_full_down_volume_window(self):
        c = self.p["close"]
        eligible = c.notna()
        eligible["B"] = False
        peers = peer_return(c, self.ind, eligible)
        self.assertAlmostEqual(peers.A.iloc[1], c.iloc[1, 2:6].mean())
        self.assertTrue(peers.L.isna().all())
        c["A"] = np.arange(1., 301.)
        self.p["volume"].loc[self.ix[225], "A"] = np.nan
        v = build_features(self.p, self.ind, self.f, [])["pullback_vol_ratio"].A
        self.assertEqual(v.iloc[224], 0)
        self.assertTrue(np.isnan(v.iloc[284]))
        self.assertEqual(v.iloc[285], 0)

    def test_peer_with_missing_open_cannot_move_ear(self):
        self.p['open'].iloc[220,1]=np.nan
        f=build_features(self.p,self.ind,self.f,[('A',219,220)])
        ret=self.p['close'].iloc[220]/self.p['close'].iloc[219]-1
        self.assertAlmostEqual(f['ear_8k'].A.iloc[220],ret.A-ret.iloc[2:6].mean())
