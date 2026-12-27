import unittest
import pandas as pd
import numpy as np
from validation.run import neutral,mad,icstats,book,HERE
from sessions import next_session

class TestValidation(unittest.TestCase):
    def test_formula(self):
        x=np.array([.1,.2,-.1,.3])
        s=icstats(x,2)
        ir=x.mean()/x.std(ddof=1)
        self.assertAlmostEqual(s["annual"],ir*np.sqrt(6))
        self.assertAlmostEqual(s["t"],ir*np.sqrt(2))
        self.assertAlmostEqual(icstats(x,1)["hacT"],x.mean()/x.std()*2)
    def test_residual(self):
        a=np.array([0.,2,1,2,4,3,5,123])
        b=mad(a)
        self.assertEqual(a[-1],123)
        self.assertLess(b[-1],123)
        X=np.column_stack([np.ones(8),np.arange(8),np.arange(8)%2])
        z=neutral(b,X)
        self.assertTrue(np.allclose(X.T@z,0))
        self.assertAlmostEqual(z.std(ddof=1),1)
    def test_trade(self):
        days=pd.date_range("2024-02-01",periods=3)
        px=pd.DataFrame([[1.,1],[2,1],[1,3]],index=days)
        w=np.eye(2)
        gross,_=book(px,days[:2],w,0)
        net,t=book(px,days[:2],w,.001)
        np.testing.assert_allclose(gross,[1.,2.,6.])
        self.assertAlmostEqual(net.iloc[-1],6*(1-.001)/(1+.001)**2)
        self.assertLess(net.iloc[-1],gross.iloc[-1])
    def test_results(self):
        root=HERE/"output/20261219T120508111705"
        g=pd.read_csv(root/"monthly.csv")
        self.assertEqual(g.key.nunique(),18)
        self.assertTrue((g.buy<g.exit).all())
        self.assertTrue(all(next_session(d)==a for d,a in g[["signal","buy"]].drop_duplicates().values))
        self.assertEqual(len(pd.read_csv(root/"duplicates.csv")),153*5)
        self.assertEqual((root/"index.html").read_text("utf8").count("<svg"),18*4)
        a=pd.read_csv(root/"groups.csv")
        self.assertTrue((a.cagr<=a.grossCagr).all())
