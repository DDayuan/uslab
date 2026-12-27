import unittest
import numpy as np
import pandas as pd
from .language import evaluate, parse
from .library import originals, panels, library
from .factors import catalog

IDS=[1,2,3,4,8,9,10,12,13,14,15,16,18,19,20,22,23,24,26,29,30,33,34,35,37,38,40,44,45,46,49,51,52,53,54,55,60,101]

def fixture():
    rng=np.random.default_rng(106)
    def draw():return pd.DataFrame(rng.random((315,12)))
    c=draw()*20+45
    v=draw()*500+200
    return dict(close=c,open=c+draw()-.5,high=c+draw()+1,low=c-draw()-1,volume=v,
                volume_unit=c*0+1,price_scale=c*0+1)

class Library(unittest.TestCase):
    def test_registry(self):
        records=catalog()[:101]
        self.assertEqual(sum(r['status']=='executable' for r in records),39)
        self.assertEqual(sum(r['status']=='missing_inputs' for r in records),62)
        self.assertEqual(len([r for r in records if r.get('review')]),38)

    def test_benchmark(self):
        from .reproduce import diagnostics
        p=fixture()
        for a in p.values():a.index=pd.bdate_range('2023-11-01',periods=len(a))
        score=p['close'].copy()
        groups=pd.Series([1]*6+[2]*6)
        rec=diagnostics({'A101':score},p['open'],groups,20)[0]
        self.assertEqual(rec['days'],len(score.loc['2024':])-25)
        self.assertIsNotNone(rec['hac_t'])

    def test_parse(self):
        for expr in ['delay(open,-1)','delay(close,0)','open.real','a[1]','__import__("os")','open;close',
                     'correlation(open,volume,2.5)','ts_max(close,99999)','close^9999','rank(1)','returns + target']:
            with self.subTest(expr=expr),self.assertRaises(ValueError):parse(expr)
        c=pd.DataFrame({'A':[1.,2.,np.nan],'B':[1.,3.,4.]})
        f=lambda s:evaluate(parse(s),{'close':c})
        self.assertEqual(f('rank(close)').iloc[0,0],.75)
        self.assertEqual(f('ts_argmax(close,2)').iloc[1,0],2)
        self.assertTrue(np.isnan(f('close>1?close:0').iloc[-1,0]))
        self.assertTrue(f('close/(close-close)').isna().all().all())
        self.assertTrue(f('correlation(close,close-close,2)').isna().all().all())

    def test_all(self):
        p=fixture()
        a=library(p)
        self.assertEqual(list(a),[f'A{i:03}' for i in IDS])
        self.assertEqual(len(originals()),38)
        for k,x in a.items():
            with self.subTest(k=k):
                self.assertTrue(np.isfinite(x.iloc[-1]).all())
                self.assertGreater(x.notna().sum().sum(),0)
        self.assertTrue(a['A019'].iloc[:250].isna().all().all())
        self.assertTrue(a['A024'].iloc[:199].isna().all().all())
        self.assertTrue(a['A045'].dropna().size>0)

    def test_no_lookahead_split(self):
        p=fixture()
        old=library(p)
        p['volume_unit'].iloc[:300]=.25
        p['volume']*=4
        for k in ['open','high','low','close']:p[k]/=4
        p['close'].iloc[304:]=200
        now=library(p)
        for k in old:
            with self.subTest(k=k):
                np.testing.assert_allclose(now[k].iloc[:300],old[k].iloc[:300],equal_nan=True,atol=1e-8)
        self.assertAlmostEqual(now['A009'].iloc[300,0],old['A009'].iloc[300,0]/4)
        self.assertEqual(now['A009'].iloc[304,1],now['A009'].iloc[304,1])

    def test_raw_and_edges(self):
        p=fixture()
        p['close'].iloc[-1]=p['low'].iloc[-1]
        v=library(p)
        self.assertTrue(v['A053'].iloc[-1].isna().all())
        self.assertTrue(v['A054'].iloc[-1].eq(0).all())
        for k in ('A046','A049','A051'):
            self.assertFalse(v[k].iloc[-1].isna().any())
        for name in ('A003','A009','A029','A035','A101'):
            self.assertIn(name,[r['id'] for r in catalog()])

    def test_reference(self):
        from .reference_test import reference
        p=fixture()
        got=library(p)
        want=reference(p)
        self.assertEqual(set(got),set(want))
        for k in got:
            with self.subTest(k=k):
                np.testing.assert_allclose(got[k].iloc[-20:],want[k].iloc[-20:],atol=1e-8,equal_nan=True)
