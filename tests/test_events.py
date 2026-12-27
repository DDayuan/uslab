import json, unittest
import numpy as np
import pandas as pd
from sessions import calendar
from events.panel import event_bounds
from events.study import fit,predict,allocate,datasets,OUT,DAY
from events.watch import targets,fingerprint

class EventContracts(unittest.TestCase):
    def test_announcements(self):
        sch=calendar().schedule.loc["2025-01-02":"2025-01-08"]
        day="2025-01-03"
        self.assertEqual(event_bounds(day,day,day+"T13:00:00Z",sch),(0,1))
        self.assertEqual(event_bounds(day,day,day+"T21:05:00Z",sch),(0,2))
        self.assertIsNone(event_bounds(day,"2025-01-06",day+"T21:05:00Z",sch))

    def test_monthend(self):
        self.assertEqual(targets("2026-12-21T12:30:00Z"),["2026-12-31","2027-01-04","2027-02-01","2027-03-01"])
        self.assertEqual(targets("2026-12-31T21:01:00Z")[0],"2027-01-29")

    def test_monotone(self):
        m=fit([1,2,2,3,4],[1,3,5,1,8])
        np.testing.assert_allclose(predict([1,2,3,4],m),[1,3,3,8])
        self.assertTrue(np.isnan(predict([5],m)[0]))

    def test_risk(self):
        a=pd.DataFrame(dict(relative=np.arange(20),forecast=[1.]*20,vol=[1.]*19+[2.]))
        b=allocate(a)
        np.testing.assert_allclose(b.ratio.tail(2),[2/3,1/3])
        self.assertEqual(allocate(a.assign(forecast=-1)).ratio.sum(),0)

@unittest.skipUnless((OUT/"manifest.json").exists(),"local run required")
class LocalSnapshot(unittest.TestCase):
    def test_labels(self):
        a,_=datasets(True)
        b,_=datasets(False)
        self.assertTrue(a.end1.dropna().le("2024-12-31").all())
        self.assertTrue(b.trade.gt("2024-12-31").all())
        self.assertTrue((b.ready<=b.signal).all() and (b.signal<b.trade).all())
        self.assertTrue(b.loc[b.trade==b.trade.max(),"r1"].isna().all())
        self.assertTrue((b.peers>=1).all())
        self.assertFalse(any(r.t in r.peerList.split() for r in b.itertuples()))

    def test_weight_comparison(self):
        b=pd.read_csv(OUT/"weights.csv")
        self.assertTrue((b.loc[~b.selected,["equal","inverse","ratio"]]==0).all().all())
        np.testing.assert_allclose(b.groupby("trade")[["equal","inverse","ratio","universe"]].sum(),1.)
        self.assertFalse(b.duplicated(["trade","t"]).any())

    def test_net_values(self):
        nav=pd.read_csv(OUT/"nav.csv")
        for r in pd.read_csv(OUT/"performance.csv").itertuples():
            p=nav[r.method+str(r.cost)]
            self.assertAlmostEqual(r.dd,1-(p/p.cummax().clip(lower=1)).min())
            self.assertAlmostEqual(r.gain,p.iloc[-1]-1)

    def test_future_revisions(self):
        v=pd.read_csv(OUT/"revisions.csv")
        for j in (1,2):
            self.assertTrue(v.loc[v["end"+str(j)]>DAY,"return"+str(j)].isna().all())
        self.assertTrue(v.loc[v.status.str.contains("异值|冲突"),"fraction"].isna().all())

    def test_run_receipts(self):
        for f,d in json.loads((OUT/"manifest.json").read_bytes()).items():
            self.assertEqual(fingerprint(OUT.parents[2]/f),d)
        report=json.loads((OUT/"loop.json").read_bytes())
        self.assertEqual(report["model"],fingerprint(OUT/"model.json"))
        self.assertEqual(report["engine"],"FactorRDLoop")
