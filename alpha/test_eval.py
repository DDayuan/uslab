import unittest
import numpy as np
import pandas as pd
from .evaluate import labels, folds, weights, leg, ic, summarize, fit

class Eval(unittest.TestCase):
    def test_partial_month(self):
        from .evaluate import period_end
        dates=pd.to_datetime(['2025-11-28','2025-12-01','2025-12-03'])
        nav=pd.DataFrame({'x':[1.,2.,3.]},index=dates)
        self.assertEqual(period_end(nav,'M').index[-1],dates[-1])
        self.assertEqual(period_end(nav,'Y').index[-1],dates[-1])

    def test_shift(self):
        x=pd.DataFrame({'a':np.arange(1.,60.)})
        self.assertAlmostEqual(labels(x,20,2).iloc[0,0],23/3-1)
        self.assertAlmostEqual(labels(x,40,5).iloc[0,0],46/6-1)
        self.assertTrue(labels(x,40,5).iloc[-45:].isna().all().all())

    def test_time(self):
        ix=pd.bdate_range("2022-03-07","2026-12-18")
        splits=list(folds(ix))
        self.assertEqual([ix[v[0]].year for _,v in splits],[2024,2025,2026])
        for t,v in splits:
            self.assertLess(t[-1]+45,v[0])
            self.assertEqual(ix[v[0]].year,ix[v[-1]].year)

    def test_weight(self):
        x=pd.Series([1.,1.]+list(range(2,11)))
        w=weights(x,10)
        self.assertAlmostEqual(w[0],.05)
        self.assertAlmostEqual(w.sum(),1.)
        p=pd.DataFrame(np.ones((3,len(x))))
        p.iloc[-1,2]=np.nan
        with self.assertRaises(ValueError):leg(p,w)
        with self.assertRaises(ValueError):weights(x[:8],10)

    def test_ic(self):
        x=pd.DataFrame([[1.,1.,2.],[1.,1.,1.]])
        self.assertAlmostEqual(ic(x,-x).iloc[0],-1)
        self.assertTrue(np.isnan(ic(x,x).iloc[1]))
        self.assertIsNone(summarize(pd.Series([1.]),20)['hac_t'])

    def test_repro(self):
        rng=np.random.default_rng(1)
        x=rng.normal(size=(100,30,3))
        y=x[:,:,0]
        a=fit(x,y,np.arange(50),np.arange(80,90))
        self.assertGreater(a.std(),0)
        x[50:80]=999
        np.testing.assert_array_equal(a,fit(x,y,np.arange(50),np.arange(80,90)))
