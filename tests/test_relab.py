import unittest
from copy import deepcopy
import numpy as np
import pandas as pd
from relab.run import HERE, LAB, graph, validate, decompose, verify_lab
from feeds import read, digest


class Relations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        verify_lab()
        cls.docs = read(HERE/"evidence.json")["records"]
        cls.p = pd.read_csv(LAB/"panel.csv")
        validate(cls.docs, cls.p)

    def test_no_lookahead_or_false_orders(self):
        before = graph(self.docs, "2026-02-24")
        after = graph(self.docs, "2026-02-25")
        self.assertFalse(any(e["kind"]=="commitment" for e in before))
        self.assertEqual([(e["a"],e["b"]) for e in after if e["kind"]=="commitment"],[("AMD","META")])
        self.assertFalse(any("nv26" in e["docs"] for e in after))
        last = graph(self.docs,"2026-11-30")
        self.assertEqual([e["docs"] for e in last if e["kind"]=="supply"],[["nv24","nv26"]])
        self.assertEqual({e["kind"] for e in last if (e["a"],e["b"])==("NVDA","TSLA")},
                         {"competition","plan"})
        self.assertEqual({e["kind"] for e in last if {e["a"],e["b"]}=={"NVDA","GOOGL"}},
                         {"competition","plan","deployment","media"})

    def test_reprints_events_and_repeat_mentions(self):
        m = next(r for r in self.docs if r["source"] == "media")
        copy = dict(m,id="copy",mentions=m["mentions"]+["NVDA"])
        second = dict(m,id="later",story="parallel")
        pair = graph([m,copy,second],"2026-11-30")
        self.assertEqual(len(pair),6)
        self.assertTrue(all(e["stories"]==2 and e["events"]==1 for e in pair))
        bad=deepcopy(m)
        bad["claims"] = self.docs[0]["claims"]
        with self.assertRaises(ValueError):
            validate([bad],self.p)

    def test_reconciliation_and_provenance(self):
        m = read(HERE/"output"/"manifest.json")
        for path,h in m["files"].items():
            self.assertEqual(digest((HERE/path).read_bytes()),h)
        bad = dict(self.docs[0],published="2023-02-21")
        with self.assertRaises(ValueError):
            validate([bad], self.p)
        s=pd.read_csv(LAB/"models.csv")
        stats, rows = decompose(self.p,s[(s.months==6)&(s.model=="ridge")])
        self.assertEqual((len(stats),len(rows)),(18,427))
        x=pd.DataFrame(rows)
        for k in ["withinScore","withinReturn","adjustedScore","adjustedReturn"]:
            self.assertTrue(np.allclose(x.groupby(["day","sector"])[k].sum(),0))
        self.assertAlmostEqual(np.mean([r["partial"] for r in stats]),-.009808,places=6)
        self.assertEqual(read(HERE/"output"/"research.json")["stats"],stats)
