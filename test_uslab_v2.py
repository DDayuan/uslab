"""Synthetic data only. No local archives required."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

import uslab_v2 as v
from alpha.families import build_features
from alpha.signals import REPORTS
from sessions import calendar


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ix = calendar().sessions_in_range("2022-03-07", "2026-12-24")
        rng = np.random.default_rng(13)
        cols = [f"X{i:02d}" for i in range(77)]
        cls.ind = pd.Series(np.arange(77) % 8, index=cols)

        def draw():
            return pd.DataFrame(
                rng.standard_normal((len(ix), 77)), index=ix, columns=cols
            )

        c = 100 * np.exp((draw() * 0.018).cumsum())
        cls.op = c * np.exp(draw() * 0.005)
        cls.p = {
            k: f.loc[: v.fi.DAY]
            for k, f in dict(
                close=c,
                open=cls.op,
                high=c * 1.03,
                low=c * 0.97,
                volume=np.exp(draw()),
                volume_unit=c * 0 + 1,
            ).items()
        }
        fin = {
            k: (0.05 + draw() * 0.013).loc[: v.fi.DAY] for k in [*REPORTS, "salesYield"]
        }
        cls.d = build_features(cls.p, cls.ind, fin, [(t, 300, 302) for t in cols])
        cls.sales = fin["salesYield"]
        cls.spans = v.windows(cls.p["open"].index, cls.op)
        cls.ok, cls.x, cls.vol = v.features(cls.p, cls.ind, cls.d, cls.sales)

    def test_universe(self):
        self.assertEqual(len(self.x), 29)
        self.assertEqual([len(g) for g in v.FAM.values()], [14, 9, 2, 4])
        up = self.d["prior_20d_ret"].gt(0)
        for k in ("own_pe_gap", "own_ps_gap", "own_pfcf_gap"):
            self.assertTrue(self.x[k].where(up).count().sum() > 0)
            self.assertTrue(self.x[k].where(~up).count().sum() > 0)
        self.assertTrue((self.ok.sum(axis=1).iloc[-20:] == 77).all())
        self.assertEqual(len(self.spans["internal"]), 103)

    def test_valuation(self):
        y = self.sales * 0 + 1
        me = v.month_ends(y.index)
        y.iloc[me[11] + 1] = 2
        gap = v.rolling_gap(y)
        self.assertTrue(gap.iloc[: me[11] + 1].isna().all().all())
        self.assertEqual(gap.iloc[me[11] + 1, 0], 1)
        y.iloc[me[:19]] = 2
        self.assertEqual(v.rolling_gap(y).iloc[me[39] + 1, 0], 0)

    def test_future_and_missing(self):
        tr, yr = next(v.folds(self.ok.index))
        a, _ = v.targets(self.p["open"], self.ok, self.vol, tr)
        late = self.p["open"].copy()
        late.iloc[yr[0] :] *= 3
        b, _ = v.targets(late, self.ok, self.vol, tr)
        for y, z in zip(a, b):
            pd.testing.assert_frame_equal(y, z)
        late.iloc[202, 0] = np.nan
        (raw, adj), audit = v.targets(late, self.ok, self.vol, tr)
        self.assertTrue(raw.iloc[200].isna().all())
        self.assertTrue(raw.notna().equals(adj.notna()))
        self.assertTrue(audit["incomplete_labels"])
        alt = {k: f.copy() for k, f in self.x.items()}
        for f in alt.values():
            f.iloc[yr[0] :] = 0
        self.assertEqual(v.select(alt, tr, a[1])[0], v.select(self.x, tr, a[1])[0])

    def test_windows_and_training(self):
        days = np.unique(np.concatenate(list(self.spans.values())))
        with TemporaryDirectory() as td, patch.object(v, "RUNS", [(42, False)]):
            scores = v.score_all(self.p, self.ind, self.d, self.sales, days, Path(td))
            self.assertEqual(len(scores), 4)
            for score in scores.values():
                self.assertTrue(score.iloc[days].notna().equals(self.ok.iloc[days]))
            info = v.fr.read(Path(td) / "audit.json")
            self.assertEqual(len(info), 3)
            for fold in info:
                self.assertEqual(len(fold["fits"]), 4)
                self.assertTrue(fold["settled"] < fold["start"])
                for item in fold["fits"]:
                    if item["arm"] in "BD":
                        self.assertEqual(sum(item["up"].values()), 0)
            tag = dict(arm="D", seed=42, control=False, earlier=self.p["open"])
            rows = v.evaluate(
                scores["D", 42, False],
                self.op,
                self.ok,
                self.ind,
                self.spans,
                tag,
                range(20),
            )
            self.assertEqual(len(rows), 100)
            for w in self.spans:
                subset = [r for r in rows if r["window"] == w]
                self.assertEqual(len(set(r["rank_ic"] for r in subset)), 1)
                self.assertEqual(sorted(r["offset"] for r in subset), list(range(20)))
            refs = [dict(r, arm=k) for r in rows for k in [v.fr.PRICE, v.fr.B, *v.ARMS]]
            v.report(
                pd.DataFrame([dict(r, control=c) for r in refs for c in (True, False)]),
                Path(td),
            )
            self.assertTrue((pd.read_csv(Path(td) / "paired.csv").net_wins == 0).all())


if __name__ == "__main__":
    unittest.main()
