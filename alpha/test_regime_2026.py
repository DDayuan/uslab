import unittest
import pandas as pd
import numpy as np
from .regime_2026 import period_days, basket, compare_groups

class RegimeChecks(unittest.TestCase):
    def test_no_boundary_crossing(self):
        ix=pd.bdate_range('2025-12-01','2026-12-24')
        for window,days in period_days(ix).items():
            self.assertEqual(ix[days[0]].month,7 if window=='H2' else 1)
            self.assertTrue((ix[days+22].year==2026).all())
            if window=='H1':
                self.assertLessEqual(ix[days[-1]+22],pd.Timestamp('2026-06-30'))
                self.assertGreater(ix[days[-1]+23],pd.Timestamp('2026-06-30'))

    def test_realized_costs_and_inactive(self):
        op=pd.DataFrame(10.,index=pd.bdate_range('2026-01-01',periods=46),columns=list('ABCDEFGHIJKL'))
        scores=op.copy()
        scores.iloc[0,10:]=np.nan
        a,monthly,curve=basket(op,scores,np.arange(21),True)
        self.assertEqual(a['cash_periods'],1)
        self.assertAlmostEqual(monthly[0]['net'],0.)
        self.assertAlmostEqual(a['gain'],.999/1.001-1)
        b,_,_=basket(op,scores,np.arange(21),False)
        self.assertEqual(b['cash_periods'],0)
        op.iloc[22,0]=np.nan
        with self.assertRaises(ValueError):
            basket(op,scores,np.arange(21),False)

    def test_comparing_within_industries(self):
        r=pd.DataFrame([[.1,.2,.4,.5,-.9],[.1,.2,.4,.5,-.9]])
        mask=pd.DataFrame([[True,False,True,False,True]]*2)
        row=compare_groups(r,mask,~mask,pd.Series(['a','a','b','b','c']))
        self.assertAlmostEqual(row['same_industry_gap'].mean(),-.1)
        self.assertEqual(row['paired_industries'].min(),2)
        self.assertLess(row['gap'].mean(),-.1)
