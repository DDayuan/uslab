import unittest
import numpy as np
import pandas as pd

from .diagnostics import (measure, blame, diagnose, classify, retention,
                          FAMILY, PROFILE, quadrants)


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.dates=pd.bdate_range("2024-08-01",periods=90)
        self.days=np.arange(65)
        self.op=pd.DataFrame(np.full((90,12),100.),index=self.dates)
        self.ind=pd.Series(['a','b']*6)
        self.s=self.op*0+np.arange(12)
        self.ok=self.s.notna()

    def test_cost_boundaries_tie_and_drift(self):
        self.s.iloc[0,1]=2.
        m,h,n,y=measure(self.s,self.op,self.days,self.ind,2,self.ok)
        self.assertEqual(m['periods'],4)
        self.assertAlmostEqual(h.iloc[0].weight,.05)
        self.assertEqual(h.exit.max(),self.dates[82])
        self.assertAlmostEqual(h.iloc[0].net,.999/1.001-1)
        self.assertAlmostEqual(n.pool.iloc[-1],.999/1.001)
        self.assertLess(n.nav.iloc[-1],n.pool.iloc[-1])
        self.assertTrue(h.groupby('signal').weight.sum().round(6).eq(1).all())
        self.assertEqual(y[0]['year'],2024)

    def test_unverified_price_rejected_even_when_not_picked(self):
        self.op.iloc[22,0]=np.nan
        with self.assertRaisesRegex(ValueError,'unverified'):
            measure(self.s,self.op,self.days,self.ind,2,self.ok)

    def test_sparse_legacy_and_full_universe(self):
        old=self.s.copy()
        old.loc[:,0:1]=np.nan
        m,h,n,_=measure(old,self.op,self.days,self.ind,2,self.ok,legacy=True)
        self.assertEqual(m['inactive'],4)
        self.assertTrue(h.empty)
        self.assertTrue(n.nav.eq(1).all())
        with self.assertRaisesRegex(ValueError,'support'):
            measure(old,self.op,self.days,self.ind,2,self.ok)

    def test_only_real_mistakes_and_signed_contributions(self):
        h=pd.DataFrame(dict(signal=[1,1,2,2],net=[-.2,.04,-.06,.08],pool_net=[0.]*4))
        h=classify(h)
        self.assertEqual(h.error.tolist(),[True,False,False,False])
        self.assertEqual(h.comparison.tolist(),[False,False,True,True])
        self.assertEqual(h.winner.tolist(),[False,True,False,True])
        avg=dict.fromkeys(FAMILY,-1.)
        rank=dict.fromkeys(FAMILY,.1)
        avg['risk']=.5
        rank['risk']=-.02
        target,stats=blame(avg,rank)
        self.assertEqual(target,'risk')
        rank['event']=np.nan
        self.assertIsNone(blame(avg,rank)[0])
        self.assertIsNone(retention(-.1,-.2))

    def test_no_dispatch_and_holdout_rejection(self):
        p={k:self.s for k in (*FAMILY,*PROFILE)}
        m,h,n,y=measure(self.s,self.op,self.days,self.ind,2,self.ok)
        d=diagnose(p,p,self.op,self.days,h,[dict(m,delay=i) for i in (1,2,3,5)],y)
        self.assertIsNone(d['target_family'])
        self.assertEqual(d['errors'],0)
        self.assertEqual(d['signal_end'],str(self.op.index[-26].date()))
        self.op.index=pd.bdate_range('2025-06-01',periods=90)
        with self.assertRaisesRegex(ValueError,'discovery'):
            diagnose(p,p,self.op,self.days,h,[],[])

    def test_quadrants_only_eligible(self):
        self.ok[0]=False
        data=dict(own_pe_gap=self.s,idio_ret_60=self.s)
        q=quadrants(data,self.ok,self.op,self.ind,self.days)
        self.assertEqual(q['n'].sum(),10*4)
        self.assertEqual(len(q),4)
