"""R2 regression tests. All inputs are read-only historical snapshots or math examples."""
from pathlib import Path
import unittest

import numpy as np
import pandas as pd

from factorlab.data import FACTORS, EXTRA, HORIZONS, build, labels, quote_units, unique
from factorlab.models import (frames, grad, ic, mean_graph, neural, partial_ic, past, ranks,
                              ridge, top_gap, train_arrays)
from factorlab.run import diagnostic
from feeds import read, digest
from tech.market import CACHE


class Math(unittest.TestCase):
    def test_monotone_and_u(self):
        x = np.arange(-2., 3.)
        self.assertAlmostEqual(ic(x, x**3), 1.)
        u = diagnostic(x, x**2)
        self.assertAlmostEqual(u["ic"], 0.)
        self.assertAlmostEqual(u["tailsIC"], 1.)
        self.assertTrue(np.isnan(ic(x, x*0)))
        np.testing.assert_allclose(ranks([2, 2, 3]).ravel(), [-.5, -.5, 1])

    def test_label_alignment(self):
        px = pd.DataFrame({"A":[10, 20, 40, 60, 30]})
        forward = labels(px, [1, 3, 4], 1)
        self.assertEqual(forward.loc[1, "A"], 2)
        self.assertEqual(forward.loc[3, "A"], -.5)
        self.assertTrue(pd.isna(forward.loc[4, "A"]))

    def test_no_filling_and_split_units(self):
        self.assertIsNone(unique([dict(start=1, end=2, val=i) for i in (3,4)], 1, 2))
        x = dict(end="2024-04-01", filed="2024-05-01", signal="2024-05-31", shares=8)
        splits = {"2024-06-10": 10}
        self.assertEqual(quote_units(10, splits, x)[0], (100,8))
        self.assertEqual(quote_units(10, splits, dict(x,signal="2024-06-30"))[0], (10,80))
        self.assertIsNone(quote_units(10, {"2024-04-12":10}, x)[0])

    def test_graph_and_ties(self):
        adj = mean_graph(["A","A","A","B"])
        np.testing.assert_allclose(adj.sum(axis=1), [1,1,1,0])
        np.testing.assert_allclose(adj.diagonal(), np.zeros(4))
        np.testing.assert_allclose(adj @ [1,3,9,12], [6,5,2,0])
        self.assertAlmostEqual(top_gap(np.ones(8), np.arange(8)), 0)
        self.assertAlmostEqual(top_gap(np.array([1,2,3,3]), np.array([0,0,1,3]),1), 1)

    def test_partial_rank_disappears_with_perfect_control(self):
        x = np.arange(8.)
        self.assertTrue(np.isnan(partial_ic(x, x**3, ranks(x))))
        self.assertAlmostEqual(partial_ic(x, x**3, np.ones((8,1))), 1.)

    def test_gradient_including_message_weights(self):
        rng = np.random.default_rng(2)
        x = rng.normal(size=(8, 6))
        y = rng.normal(size=8)
        params = [rng.normal(size=shape) for shape in [(6,3), (3,), (3,), (1,)]]
        def loss():
            w, b, v, c = params
            return np.mean((np.tanh(x@w + b)@v + c - y)**2)
        for p, g in zip(params, grad(x, y, *params)):
            for k in np.ndindex(p.shape):
                before = p[k]
                p[k] = before + 1.e-6
                hi = loss()
                p[k] = before - 1.e-6
                lo = loss()
                p[k] = before
                self.assertAlmostEqual(g[k], (hi-lo)/2.e-6, places=6)
        self.assertFalse(np.allclose(neural(x,y,x,0), neural(x,y,np.zeros_like(x),0)))


FOLDER = CACHE/"20261216T002545-retry"
OUT = Path(__file__).resolve().parents[1]/"factorlab"/"output"/FOLDER.name


@unittest.skipUnless((FOLDER/"manifest.json").exists(), "requires archived market batch")
class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m, cls.df, cls.n = build(FOLDER)

    def test_snapshot(self):
        d = self.df
        self.assertEqual((len(d), self.n, d.accession.nunique()), (1425,1200,493))
        self.assertEqual((len(FACTORS), len(EXTRA)), (11,5))
        self.assertTrue(d.eps_revision.isna().all())
        self.assertTrue((d.filed < d.signal).all())
        self.assertTrue((d.bridgeFiled.dropna() < d.loc[d.bridgeFiled.notna(), "filed"]).all())
        self.assertTrue(d.loc[d.signal < "2023-03", "momentum"].isna().all())
        self.assertGreater(d.sales_change.max(), 1.)
        self.assertLess(d.fcf_yield.min(), 0.)
        for h in HORIZONS:
            self.assertEqual(d[f"r{h}"].isna().sum(), h*25)
        for t in ("NVDA", "TSLA", "AMZN"):
            self.assertTrue(d[d.t==t].common.any())
        self.assertFalse(d[(d.t=="GOOGL") & (d.signal=="2026-11-30")].common.item())

    def test_training_purge_and_unknown_outcomes(self):
        timeline = frames(self.df, 6)
        case = next(f for f in timeline if f.entry=="2025-01-02")
        train = past(timeline, case.signal)
        self.assertTrue(all(f.exit <= case.signal for f in train))
        self.assertFalse(any(f.entry == "2024-07-01" for f in train))
        initial = ridge(train, case, "ridge")
        case.y[:] = -123
        case.actual = np.full_like(case.actual, 123.)
        new = ridge(train, case, "ridge")
        np.testing.assert_allclose(initial[0], new[0])
        self.assertEqual(initial[1], new[1])
        x,y = train_arrays(train, "peer")
        self.assertEqual(x.shape, (len(y), 2 * len(FACTORS)))

    def test_reproduce_reference_cash_ic(self):
        data = self.df.dropna(subset=["r1"])
        values = [ic(g.cash_roa, g.r1) for _,g in data.groupby("signal")]
        self.assertEqual(len(values),56)
        self.assertAlmostEqual(float(np.mean(values)), -.00388736, places=7)

    @unittest.skipUnless((OUT/"manifest.json").exists(), "requires R2 replay artifacts")
    def test_report_and_hashes(self):
        m = read(OUT/"manifest.json")
        self.assertEqual(m["batch"], self.m["id"])
        for folder, names in [(FOLDER,"sources"), (OUT,"outputs"), (OUT.parents[2],"code")]:
            for item, meta in m[names].items():
                expected = meta["sha256"] if names == "sources" else meta
                self.assertEqual(digest((folder/item).read_bytes()), expected, item)
        models = pd.read_csv(OUT/"models.csv")
        self.assertTrue((models.lastTrainingExit <= models.signal).all())
        self.assertTrue((models.signal < models.entry).all())
        self.assertEqual(models.query("months==6").entry.nunique(), 18)
        self.assertEqual(models.query("months==1").entry.nunique(), 23)
        self.assertTrue(models.groupby(["months","signal"]).n.nunique().eq(1).all())
        self.assertTrue(models.groupby(["months","signal"]).model.nunique().eq(7).all())


if __name__ == "__main__":
    unittest.main()
