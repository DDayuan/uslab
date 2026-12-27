import unittest
import numpy as np
import pandas as pd
from .factors import catalog, features, neutral, rank_last, decay
from .data import members, checked

def fixture():
    x = pd.DataFrame({'X': np.arange(1., 131.), 'Y': np.full(130, 3.)})
    return dict(open=x, high=2*x, low=x*.9, close=x, volume=x*10)

class Core(unittest.TestCase):
    def test_split_boundary(self):
        from .data import volume_units
        ix=pd.date_range('2024-05-01',periods=4)
        def event(d):
            return dict(date=int(pd.Timestamp(d+' 14:00',tz='UTC').timestamp()),numerator=4,denominator=1)
        unit,count=volume_units(ix,[event('2023-04-01'),event('2024-05-03')])
        self.assertEqual(count,1)
        self.assertEqual(unit.tolist(),[.25,.25,1.,1.])

    def test_future_split(self):
        p=fixture()
        p['volume']=p['volume'] / 1000
        original=features(p)['CORR60'].X
        p['volume']*=10
        p['volume_unit']=p['volume']*0+.1
        p['volume_unit'].iloc[120:]=1.
        revised=features(p)['CORR60'].X
        np.testing.assert_allclose(original[:120],revised[:120],atol=1e-9)
        expected=p['close'].X.iloc[-60:].corr(np.log1p(p['volume'].X.iloc[-60:]))
        self.assertAlmostEqual(expected,revised.iloc[-1])

    def test_catalog(self):
        c = catalog()
        self.assertEqual(len([a for a in c if a['kind']=='original']),101)
        self.assertEqual(len(set(a['id'] for a in c)),116)
        self.assertIn('vwap',c[4]['missing'])
        self.assertIn('cap',c[55]['missing'])
        self.assertIn('industry',c[47]['missing'])
        self.assertEqual(c[101]['parent'],c[5]['id'])
        self.assertEqual(len(members('pilot')),25)
        self.assertTrue(set(members('pilot').index)<=set(members('tech').index))

    def test_formula(self):
        f=features(fixture())
        self.assertEqual(len(f),16)
        for k,n in [('A006',10),('A006L',60)]:
            self.assertEqual(f[k].X.first_valid_index(),n-1)
            self.assertAlmostEqual(f[k].X.iloc[-1],-1)
            self.assertTrue(f[k].Y.isna().all())
        for k,v in dict(ROC120=10/130, MAX20=1, BETA60=1/130, RSQR60=1, RESI60=0).items():
            self.assertAlmostEqual(f[k].X.iloc[-1],v)
        p=fixture()
        p['volume'].iloc[-1,0]=np.nan
        self.assertTrue(np.isnan(features(p)['A006L'].iloc[-1,0]))

    def test_scale(self):
        p=fixture()
        a=features(p)
        p['open']*=.5
        p['volume']*=2
        p['volume'].iloc[-1]=250
        np.testing.assert_allclose(a['A006L'][:-1],features(p)['A006L'][:-1],equal_nan=True)
        x=pd.Series([1.,2.,np.nan])
        self.assertEqual(checked(x,pd.Series([1.,3.,4.])).count(),1)

    def test_neutral(self):
        x=pd.DataFrame([[1.,1.,3.],[2.,2.,2.],[2.,3.,2.]],columns=list('abc'))
        q=neutral(x,pd.Series(dict(a=1,b=1,c=2)))
        self.assertTrue(q.c.isna().all())
        self.assertEqual(q.a.iloc[-1],-.5)
        self.assertAlmostEqual(rank_last(x,3).a.iloc[-1],2.5/3)
        self.assertAlmostEqual(decay(x,3).a.iloc[-1],11/6)
