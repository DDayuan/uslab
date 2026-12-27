import unittest
import numpy as np
import pandas as pd
from .test_library import fixture
from .signals import technical, align_reports, tracks
from .tracks import arms
from .evaluate import portfolios

class Tracks(unittest.TestCase):
    def test_gap_states(self):
        from .event_check import states
        z=pd.DataFrame([[-1.,-1.,-1.,-1.,0.,np.nan]])
        s=states(dict(gap=z,gap_repair=pd.DataFrame([[1.,.8,1.2,.5,0.,0.]]),
                      relative_volume=pd.DataFrame([[2.,2.,.8,.8,1.,1.]])))
        self.assertEqual(len(s),4)
        self.assertEqual([int(a.sum().sum()) for a in s.values()],[1]*4)
        self.assertTrue((sum(a.astype(int) for a in s.values())<=1).all().all())

    def test_gap_and_pressure(self):
        p=fixture()
        for key,value in dict(open=135,high=150,low=130,close=149).items():p[key].iloc[-1]=value
        p['close'].iloc[-2]=150
        x=technical(p)
        self.assertAlmostEqual(x['gap_repair'].iloc[-1,0],14/15)
        self.assertAlmostEqual(x['pressure'].iloc[-1,0],.9)
        self.assertAlmostEqual(x['lower_wick'].iloc[-1,0],.25)
        self.assertAlmostEqual(x['upper_wick'].iloc[-1,0],.05)
        p['open'].iloc[-1]=150
        self.assertTrue(technical(p)['gap_repair'].iloc[-1].isna().all())
        p['low'].iloc[-1]=150
        self.assertTrue(technical(p)['pressure'].iloc[-1].isna().all())

    def test_scale_and_time(self):
        p=fixture()
        x=technical(p)
        for k in ('open','close','high','low'):p[k]*=2
        p['volume']/=2
        p['close'].iloc[-1]=100
        for k,y in technical(p).items():
            np.testing.assert_allclose(y.iloc[:-1],x[k].iloc[:-1],atol=1e-8,equal_nan=True)
        m=tracks(p)
        self.assertFalse((m['reversal']&m['continuation']).any().any())
        self.assertTrue(m['reversal'].iloc[-1].equals((p['close'].iloc[-2]<p['close'].iloc[-22])))

    def test_report_clock(self):
        dates=pd.date_range('2025-01-01',periods=4)
        rows=pd.DataFrame(dict(t=['A','A'],signal=dates[[1,3]],filed=dates[[0,2]],quality=[2.,np.nan]))
        x=align_reports(rows,dates,['A'],['quality'])['quality']
        self.assertTrue(np.isnan(x.iloc[0,0]))
        self.assertEqual(x.iloc[2,0],2.)
        self.assertTrue(np.isnan(x.iloc[3,0]))
        rows.loc[0,'filed']=dates[2]
        with self.assertRaises(ValueError):align_reports(rows,dates,['A'],['quality'])

    def test_arms(self):
        names,models=arms()
        self.assertEqual(len(names),len(set(names)))
        self.assertEqual(models['joint'][0],models['separate'][0])
        self.assertEqual(len(models['separate'][1]),3)

    def test_sparse(self):
        p=fixture()['open'].iloc[:10]
        p.index=pd.bdate_range('2025-01-01',periods=10)
        x=p.copy()
        x.iloc[2]=np.nan
        metrics,_,nav=portfolios({'x':x},p,np.arange(4),2,1,pd.Series(range(12)),True,skip_sparse=True)
        self.assertEqual(metrics[0]['inactive'],1)
        self.assertLess(nav.iloc[2,0],(p.iloc[3]/p.iloc[1]).mean()*.999)
        self.assertAlmostEqual(nav.iloc[-1,0],nav.iloc[2,0])
