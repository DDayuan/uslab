import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from horizon.model import split,EIGHT,walk
from feeds import ROOT,read,digest

PATH=ROOT/"horizon/output/20261218T131205155439"

@unittest.skipUnless((PATH/"manifest.json").exists(),"需要首个滚动预测批次")
class HorizonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel=pd.read_csv(PATH/"panel.csv")
        cls.forecast=pd.read_csv(PATH/"forecasts.csv")
    def test_matured_only(self):
        p=self.forecast
        self.assertTrue((p.knownThrough<=p.signal).all())
        self.assertTrue(((p.signal<p.trade)&(p.trade<p.exit)).all())
        self.assertTrue((p.actual.notna()==(p.exit<="2026-12-17")).all())
        self.assertTrue((p.groupby(["clock","h","signal","model"]).weight.sum()-1).abs().max()<1e-12)
        self.assertTrue((p.groupby(["clock","h","signal","model"]).size().groupby(level=[0,1,2]).nunique()==1).all())
    def test_direct_fit_and_future_perturbation(self):
        sample=self.panel.query("clock=='asof'").copy()
        d="2025-01-17"
        g=split(sample,EIGHT)
        training=g[g.end3<=d]
        size=training.groupby("signal").t.transform("size")
        y=training.y3-training.groupby("signal").y3.transform("mean")
        beta=np.linalg.lstsq(training[EIGHT].values/np.sqrt(size.values[:,None]),y/np.sqrt(size),rcond=None)[0]
        f=self.forecast.query("clock=='asof' and signal==@d and h==3 and model=='eight'").sort_values("t")
        test=g[g.signal==d].sort_values("t")
        np.testing.assert_allclose(f.alpha,test[EIGHT].values@beta,atol=1e-12)
        altered=sample[sample.signal<=d].copy()
        mask=altered.end3>d
        altered.loc[mask,"y3"]=100.+np.arange(mask.sum())
        _,out,_=walk(altered,3,{"eight":EIGHT},True)
        after=out[(out.signal==d)&(out.model=="eight")].sort_values("t")
        np.testing.assert_allclose(after.predicted,f.predicted,atol=1e-12)
    def test_archive(self):
        m=read(PATH/"manifest.json")
        for k,v in m["outputs"].items():self.assertEqual(digest((PATH/k).read_bytes()),v)
        w=pd.read_csv(PATH/"original_windows.csv")
        self.assertEqual(list(w.groupby("h").size()),[56,55,54])
        for _,g in w[w.separate].groupby("h"):
            self.assertTrue((g.start.iloc[1:].values>=g.end.iloc[:-1].values).all())
        i=pd.read_csv(PATH/"increment.csv")
        self.assertEqual(len(i),2*3*12)
