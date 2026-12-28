from unittest import TestCase
import numpy as np
import pandas as pd
from .state_pilot import observable, balanced, style_gap


class StateTests(TestCase):
    def test_asof_and_missing(self):
        close=pd.DataFrame(np.tile([100.,100.,100.],(60,1)))
        close.iloc[21]=[110.,90.,110.]
        close.iloc[42]=[115.,85.,110.]
        close.iloc[43]=[100.,110.,120.]
        op=close*0+100
        op.iloc[44]=[120.,80.,100.]
        ok=op.gt(0)
        p={'open':op,'close':close}
        a=observable(p,ok)
        self.assertAlmostEqual(a.at[44,'style20'],.3)
        self.assertAlmostEqual(a.at[42,'breadth20'],2/3)
        self.assertTrue(np.isnan(a.at[43,'style20']))
        for f in (op,close):f.iloc[45:]*=7
        pd.testing.assert_frame_equal(a.iloc[:45],observable(p,ok).iloc[:45])
        op.iloc[44,2]=np.nan
        self.assertTrue(np.isnan(observable(p,ok).at[44,'style20']))

    def test_balance_retains_all_rows_and_unknowns(self):
        gap=pd.Series([.1,.2,-.1,np.nan])
        n=pd.Series([2,3,1,2])
        w=balanced(gap,n)
        self.assertAlmostEqual((w*n).sum(),8)
        self.assertAlmostEqual(w.at[3],1)
        self.assertAlmostEqual(w.at[2],3)
        self.assertAlmostEqual(w.at[0],.6)

    def test_gap_requires_both_groups(self):
        up=pd.DataFrame([[True,True],[True,False]])
        y=pd.DataFrame([[1.,2.],[.4,.2]])
        gap=style_gap(y,up,~up)
        self.assertTrue(np.isnan(gap[0]))
        self.assertAlmostEqual(gap[1],.2)
