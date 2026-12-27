import unittest
import pandas as pd
import numpy as np
from vintages.daily import DEST,market

class Timing(unittest.TestCase):
    def test_labels(self):
        d=pd.read_csv(DEST/"trials.csv")
        q=d[d.hit]
        self.assertTrue(((q.signal<=q.event)&(q.event<q.buy)&(q.buy<q.exit)).all())
        self.assertTrue(d.loc[~d.hit,"gain"].eq(0).all())
        self.assertTrue(np.allclose(d.gain-d.base,d.delta))
        self.assertFalse(d.duplicated(["trade","key","t","h"]).any())

    def test_review(self):
        q=pd.read_csv(DEST/"reviews.csv")
        self.assertTrue((q.reviewAfterClose<q.earliestOpen).all())
        self.assertTrue((q.available.isna()|(q.available<=q.reviewAfterClose)).all())
        v=q[q.event=="volumeBreak"]
        self.assertTrue(((v.volume>v.priorMedianVolume)&(v.adj>v.ceiling60)).all())

    def test_first(self):
        d=pd.read_csv(DEST/"trials.csv")
        for t,a in d[d.h==1].groupby("t"):
            p=market(t)
            for r in a.itertuples():
                w=p.loc[r.signal:r.exit].iloc[:-2]
                hits=w[w[r.key].eq(True)]
                self.assertEqual(len(hits)>0,r.hit)
                if r.hit:self.assertEqual(str(hits.index[0].date()),r.event)
