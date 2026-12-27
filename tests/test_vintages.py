import unittest
import pandas as pd
from vintages.build import OUT,delta,on_or_after

class Rules(unittest.TestCase):
    def test_conservative_timing(self):
        self.assertEqual(on_or_after("2026-12-20"),"2026-12-21")
        self.assertEqual(on_or_after("2026-12-24"),"2026-12-28")

    def test_revisions(self):
        a=dict(t="A",metric="eps",target="2026-12-31",date="2026-09-20",status="observed",
               year_ago=2,count=5,consensus=-1,commit="a",committed="2026-09-21")
        b=dict(a,committed="2026-10-20",consensus=1,count=6)
        self.assertIsNone(delta(a,b)["change"])
        self.assertTrue(delta(a,b)["countChanged"])
        self.assertEqual(delta(a,dict(b,target="2027-03-31")),"period_mismatch")
        self.assertEqual(delta(a,dict(b,year_ago=1)),"base_changed_or_unknown")
        self.assertEqual(delta(a,a),"timing")

@unittest.skipUnless((OUT/"event_candidates.csv").exists(),"requires local archive")
class Observations(unittest.TestCase):
    def test_observations(self):
        d=pd.read_csv(OUT/"quarterly.csv")
        self.assertFalse(d.duplicated(["date","metric","t","period"]).any())
        self.assertTrue((d.usableFrom>d.committed.str[:10]).all())
        self.assertTrue((d.date<=d.committed.str[:10]).all())
        self.assertTrue(d.loc[d.status!="observed","delta"].isna().all())
        self.assertEqual(d.t.nunique(),25)

    def test_period_and_split(self):
        from vintages.link import split_dates
        s=split_dates()
        d=pd.read_csv(OUT/"revisions.csv")
        q=pd.read_csv(OUT/"quarterly.csv")
        other=q[["t","metric","target","date","batch"]].rename(columns={"date":"priorDate","batch":"earlier"})
        z=d.merge(other,on=["t","metric","target","priorDate"],validate="one_to_one")
        self.assertEqual(len(z),len(d))
        self.assertTrue((z.batch==z.earlier+1).all())
        for r in z[z.metric=="eps"].itertuples():
            self.assertFalse(any(r.priorDate<dt<=r.date for dt in s[r.t]))

    def test_event_markers(self):
        a=pd.read_csv(OUT/"event_candidates.csv")
        b=a[a.status=="candidate"]
        self.assertTrue((b.usableFrom<b.marker).all())
        self.assertTrue((b.target.str[:7]==b.end.str[:7]).all())
        self.assertTrue(b[b.form=="10-K"].secQuarterSales.isna().all())
        self.assertEqual(len(b[b.t=="TSLA"]),4)
        self.assertTrue(a[a.status!="candidate"].salesEstimate.isna().all())

    def test_issuer(self):
        t=pd.read_csv(OUT/"tsla_consensus.csv")
        self.assertTrue((t.published<t.event).all())
        self.assertEqual(t.target.nunique(),4)
        n=pd.read_csv(OUT/"nvda_guidance.csv")
        self.assertTrue(n.iloc[:3].actual_millions.notna().all())
        self.assertTrue(pd.isna(n.iloc[-1].actual_millions))
        self.assertAlmostEqual(n.iloc[-1].low,126100)
        self.assertAlmostEqual(n.iloc[-1].high,133900)
