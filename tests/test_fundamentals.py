import json
from pathlib import Path
import unittest
import numpy as np
import pandas as pd
from feeds import read,digest
from audit import dates
from sessions import next_session
from fundamentals.collect import ROOT,UNIVERSE,verify
from fundamentals.data import METRICS,COMPONENTS,observation
from fundamentals.research import HERE
from fundamentals.replay import portfolio,rank_rows

OUT=HERE/"output"

class Accounting(unittest.TestCase):
    def test_unclipped_no_substitution_or_lookahead(self):
        g=pd.DataFrame([dict(t=t,growth=a,quality=b,value=c) for t,a,b,c in [
            ("one",.71,1,1),("two",.72,1,1),("miss",4,5,None),("neg",-1,-1,-1)]])
        self.assertEqual([v["t"] for v in rank_rows(g)],["two","one","neg"])
        g.loc[0,"growth"]=1.72
        g["r6"]=[-1,5,10,5]
        g["consensus"]=[0,0,0,0]
        self.assertEqual(rank_rows(g)[0]["t"],"one")
        self.assertEqual(observation([{"filed":"2026-12-17"}],"XYZ","2026-12-17",None,None,None)["issue"],"无历史申报")

    def test_tie_and_minimax(self):
        sample=pd.DataFrame([dict(t="a",growth=3,quality=3,value=1),
                             dict(t="b",growth=2,quality=2,value=2),
                             dict(t="c",growth=1,quality=1,value=3)])
        self.assertEqual(rank_rows(sample)[0]["t"],"b")
        self.assertEqual(portfolio([dict(t=t,ratio=1) for t in "abc"],2),dict.fromkeys("abc",1/3))

@unittest.skipUnless((OUT/"manifest.json").exists(),"先运行 A 的本地导出")
class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r=read(OUT/"research.json")
        cls.m=read(OUT/"manifest.json")
        cls.folder=ROOT/cls.r["id"]
        cls.hist=pd.read_csv(OUT/"factors.csv")
        cls.nav=pd.read_csv(OUT/"nav.csv",index_col="date")
        cls.w=pd.read_csv(OUT/"weights.csv")

    def test_links_and_hashes(self):
        self.assertEqual(verify(self.folder),self.m["archive"])
        for p,h in self.m["outputs"].items():
            self.assertEqual(digest((OUT/p).read_bytes()),h,p)
        for p,h in self.m["code"].items():
            self.assertEqual(digest((HERE.parent/p).read_bytes()),h,p)
        html=(OUT/"index.html").read_text("utf8")
        blob=html.split('id="data" type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(blob),self.r)

    def test_statement_dates_and_coverage(self):
        h=self.hist
        self.assertEqual(len(h),self.r["months"]*33)
        self.assertTrue((h.filed.isna()|(h.filed<h.signal)).all())
        self.assertTrue((h.bridgeFiled.isna()|(h.bridgeFiled<h.signal)).all())
        self.assertFalse(h.duplicated(["t","signal"]).any())
        for d,v in h.groupby("signal"):
            self.assertEqual(set(v.trade),{next_session(d)})
        for n in [1,3,6,12]:
            pd.testing.assert_series_equal(h.groupby("t").trade.shift(-n).fillna(""),
                                           h[f"exit{n}"].fillna(""),check_names=False)
            self.assertTrue(h[f"exit{n}"].isna().equals(h[f"r{n}"].isna()))
        self.assertTrue(h.loc[h.capex.isna(),"fcfYield"].isna().all())
        self.assertTrue((h.loc[h.net.isna(),"earningsYield"].isna()).all())
        self.assertFalse(np.isinf(h[list(METRICS)].values).any())
        self.assertTrue((h[h.t.isin(UNIVERSE)].groupby("signal").size()==25).all())
        err=pd.read_csv(OUT/"seasonal.csv")
        self.assertTrue((err.signal<err.result).all())
        np.testing.assert_allclose(err.err,abs(err.ttm/err.actual-1),atol=1e-12)

    def test_raw_analyst_forecasts_and_decision_isolation(self):
        from forward.consensus import parse
        from revisions.ledger import local_day
        for x in self.r["companies"]:
            self.assertFalse(set(x)&{"entry","allocation","fairValue","recommendation"})
            if x["t"] not in UNIVERSE:continue
            c=x["cons"]
            doc=(self.folder/(x["t"]+".html")).read_text("utf8")
            raw=parse(doc,x["t"],local_day(c["received"]))
            for k in raw:self.assertEqual(c[k],raw[k])
            if raw["next"] is not None:
                self.assertEqual(x["rawGrowth"],raw["next"]/raw["sales"]-1)
            self.assertTrue(x["business"] and x["failure"])
            if x.get("trend"):self.assertEqual(x["trend"]["end"],raw["end"])

    def test_rank_ic_manual(self):
        f=self.hist[self.hist.t.isin(UNIVERSE)].dropna(subset=["r6","growth"])
        corr=[]
        for _,v in f.groupby("signal"):
            a,b=v.growth.rank(),v.r6.rank()
            corr.append(float(np.corrcoef(a,b)[0,1]))
        row=next(x for x in self.r["validation"] if x["pool"]==25 and x["key"]=="growth" and x["h"]==6)
        self.assertAlmostEqual(np.mean(corr),row["ic"])
        self.assertEqual(len(self.r["validation"]),len(METRICS)*8)

    def test_all_daily_navs_from_source(self):
        ix=self.nav.index
        adj={}
        for t in self.w.t.unique():
            q=read(self.folder/f"{t}.yahoo.json")["chart"]["result"][0]
            adj[t]=pd.Series(q["indicators"]["adjclose"][0]["adjclose"],
                             index=dates(q["timestamp"],"America/New_York").strftime("%Y-%m-%d")).loc[ix]
        returns=pd.DataFrame(adj).pct_change().fillna(0.).to_numpy()
        for m in self.r["models"]:
            w=self.w[self.w.model==m["label"]].pivot(index="trade",columns="t",values="weight").reindex(columns=list(adj)).fillna(0)
            np.testing.assert_allclose(w.sum(axis=1),1.)
            targets=dict(zip(w.index,w.to_numpy()))
            bal=targets[ix[0]]
            nav=[]
            for d,r in zip(ix,returns):
                bal=bal*(1+r)
                nav.append(bal.sum())
                if d in targets:bal=targets[d]*nav[-1]
            np.testing.assert_allclose(self.nav[m["label"]],nav,atol=1e-10,rtol=1e-10)
            self.assertAlmostEqual(max(1-np.array(nav)/np.maximum.accumulate(nav)),m["dd"])
