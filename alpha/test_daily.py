import unittest
import numpy as np
import pandas as pd
from .daily import allocate, replay
from .evaluate import fit

class DailyTests(unittest.TestCase):
    def setUp(self):
        self.close=pd.DataFrame(np.exp(np.random.default_rng(37).normal(0,.06,(140,12)).cumsum(0)),
                                index=pd.bdate_range('2023-11-01',periods=140))
        self.score=pd.Series(np.arange(12,dtype=float))

    def test_allocation(self):
        w,dd=allocate(self.score,self.close)
        self.assertEqual((w>0).sum(),10)
        self.assertAlmostEqual(w.sum(),min(1.,.20/dd))
        self.assertTrue(np.allclose((w*self.close.pct_change().tail(20).std())[2:].std(),0))
        self.assertEqual(allocate(self.score[2:],self.close.iloc[:,2:])[0].sum(),0)

    def test_missing(self):
        self.close.iloc[-1,-1]=np.nan
        with self.assertRaises(ValueError):allocate(self.score,self.close)

    def test_contributions(self):
        z=np.random.default_rng(42).normal(size=(140,12,4))
        m={}
        y=fit(z,z[:,:,0],np.arange(90),np.array([139]),explain=m)
        self.assertTrue(np.allclose(y[0],[m[i].sum() for i in range(12)]))

    def test_no_future_sizing(self):
        scores=self.close*0+self.score
        p=dict(open=self.close,close=self.close.copy())
        _,a=replay(p,scores)
        p['close'].loc['2024-01-02':]*=2
        _,b=replay(p,scores)
        pd.testing.assert_frame_equal(a.iloc[:20],b.iloc[:20])
