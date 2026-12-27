import unittest
import numpy as np
import pandas as pd
from .test_library import fixture
from .ablation import prior_trend, comparisons, seed_options
from .evaluate import PARAMS

class TestA(unittest.TestCase):
    def test_prior(self):
        p=fixture()
        p['close'].iloc[-122]=1.
        p['close'].iloc[-22]=5.
        p['close'].iloc[-2]=3.
        p['close'].iloc[-1]=99.
        up,down=prior_trend(p)
        self.assertTrue(up.iloc[-1].all())
        self.assertFalse(down.iloc[-1].any())
        p['close'].iloc[-122]=9.
        self.assertTrue(prior_trend(p)[1].iloc[-1].all())
        self.assertFalse(up.iloc[:121].any().any())

    def test_no_leak(self):
        self.assertEqual(seed_options(42,False),{'seed':42})
        self.assertEqual(seed_options(42,True)['colsample_bytree'],1.)
        self.assertEqual(PARAMS['colsample_bytree'],.7)
        fields=comparisons()
        self.assertEqual(len(fields['price']),14)
        self.assertEqual(len(fields['plus_all']),19)
        self.assertEqual(set(fields['plus_business']+fields['plus_valuation']),set(fields['plus_all']))

class TestB(unittest.TestCase):
    def test_single_company_readout(self):
        from .inspect_company import describe
        x=pd.Series(dict(t='AAA',signal='2025-12-31',filed='2025-11-30',url='https://www.sec.gov/',
                         end='2025-09-30',industry='test',sales=1.e9,net=-100.,fcf=np.nan,
                         quality=.1,growth=.2,operating=np.nan,cfo=2.e8))
        multiples=pd.DataFrame([dict(t='AAA',basis='PE',multiple=np.nan,own_count=0,
                           peer_count=0,own_multiple=np.nan,peer_multiple=np.nan)])
        msg=describe(x,multiples,None)
        self.assertIn('无可比同行',msg)
        self.assertIn('缺失',msg)
        self.assertNotIn('nan',msg)
        self.assertIn('2025-12-31',msg)

    def test_no_peers(self):
        from .independent import valuation
        x=pd.DataFrame(dict(t=['AAA'],signal=pd.to_datetime(['2024-01-31']),industry=['one'],PE=[5.],price=[10.]))
        a=valuation(x,'PE').iloc[0]
        self.assertEqual(a.peer_count,0)
        self.assertTrue(pd.isna(a.peer_gap) and pd.isna(a.own_gap))

    def test_invalid_multiple(self):
        from .independent import ratios
        d=pd.DataFrame(dict(net=[2.,-1.,0.],capital=[12.,13.,14.],sales=[3.,5.,6.],
                            cfo=[1.,2.,3.],capex=[2.,np.nan,0.]))
        x=ratios(d)
        self.assertEqual(x.PE.iloc[0],6.)
        self.assertEqual(x.PE.count(),1)
        self.assertEqual(x.PFCF.count(),1)
        self.assertTrue(pd.isna(x.fcf.iloc[1]))

    def test_valuation(self):
        from .independent import valuation
        q=pd.DataFrame(dict(signal=pd.to_datetime(['2024-01-31','2024-02-29','2024-02-29','2024-03-29']),
             t=['A','A','B','A'],industry=['one']*4,PE=[3.,4.,8.,999.],price=[3.,4.,8.,999.]))
        v=valuation(q,'PE')
        a=v[(v.t=='A')&(v.signal==q.signal.iloc[1])].iloc[0]
        self.assertEqual(a.peer_multiple,8.)
        self.assertEqual(a.own_multiple,3.)
        self.assertTrue(pd.isna(a.peer_low_usd))
        self.assertTrue(pd.isna(v.peer_multiple.iloc[0]))
        self.assertEqual(a.peer_gap,1.)

    def test_growth_clock(self):
        from .independent import forecast, fiscal_pairs
        q=pd.DataFrame(dict(t=['A']*4,end=pd.to_datetime(['2021-12-31','2022-12-31','2023-12-31','2024-12-31']),
            signal=pd.to_datetime(['2022-03-01','2023-03-01','2024-03-01','2025-03-01']),
            assets=[100.]*4,sales=[10.,20.,25.,-500.]))
        pairs=fiscal_pairs(q)
        pred=forecast(q,pairs,'sales')
        self.assertEqual(pred.estimate.iloc[2],32.5)
        self.assertTrue(pd.isna(pred.estimate.iloc[0]))
        q.loc[3,'sales']=5e9
        self.assertEqual(forecast(q,fiscal_pairs(q),'sales').estimate.iloc[2],32.5)
        self.assertTrue((pairs.signal>pairs.prior_signal).all())
