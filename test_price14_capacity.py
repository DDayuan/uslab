"""No real archives or network required."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

import price14_capacity as ab


class CapacityTests(unittest.TestCase):
    def test_only_three_changes(self):
        rng = np.random.default_rng(7)
        dates = pd.DatetimeIndex(
            [
                d
                for y in (2022, 2023, 2024)
                for d in pd.bdate_range(f"{y}-03-01", periods=100)
            ]
        )

        def field():
            return pd.DataFrame(rng.normal(size=(len(dates), 77)), index=dates)

        p = {
            col: np.exp(0.01 * field())
            for col in ("open", "close", "high", "low", "volume")
        }
        data = {k: field() for k in ab.BASE}
        p["open"].iloc[80, 1] = np.nan
        before = dict(ab.jm.PARAMS)
        va = np.arange(200, 240)
        ref, _, refaudit = ab.jm.predict(p, data, ab.fr.PRICE, 42, False, va)
        p0, a = ab.fit(p, data, va, 42, False, "P0")
        p1, b = ab.fit(p, data, va, 42, False, "P1")
        pd.testing.assert_frame_equal(ref, p0, check_exact=True)
        pd.testing.assert_frame_equal(p0.notna(), p1.notna())
        self.assertEqual(a, refaudit)
        self.assertEqual(ab.jm.PARAMS, before)
        self.assertEqual(
            b["params"],
            dict(a["params"], max_depth=2, num_leaves=4, min_data_in_leaf=300),
        )
        for k in (
            "train_rows",
            "train_days",
            "predicted_rows",
            "incomplete_labels",
            "features",
            "train_end",
            "validation_start",
        ):
            self.assertEqual(a["folds"][0][k], b["folds"][0][k])
        self.assertTrue(a["folds"][0]["incomplete_labels"])
        self.assertLess(
            a["folds"][0]["train_end"] + 45, a["folds"][0]["validation_start"]
        )
        p["open"].iloc[241:] *= 2
        pd.testing.assert_frame_equal(
            p1, ab.fit(p, data, va, 42, False, "P1")[0], check_exact=True
        )

    def grid(self):
        return pd.DataFrame(
            [
                dict(
                    arm=arm,
                    seed=s,
                    offset=j,
                    window=w,
                    control=c,
                    days=100,
                    periods=5,
                    start="a",
                    end="b",
                    pool_gain=0.10,
                    **dict.fromkeys(ab.FIELDS, 0.11 if arm == "P0" else 0.12),
                )
                for s, c in ab.v.RUNS
                for arm in ("P0", "P1")
                for j in range(20)
                for w in ["discovery", "internal", "H1", "H2", "YTD"]
            ]
        )

    def test_pairs(self):
        x = self.grid()
        _, delta, pairs = ab.summarize(x.sample(frac=1, random_state=41))
        np.testing.assert_allclose(pairs.gain, 0.01)
        self.assertEqual(delta.loc[("H2", False), "return_wins"], 100)
        self.assertEqual(delta.loc[("H2", True), "pairs"], 20)
        with self.assertRaises(ValueError):
            ab.summarize(x.iloc[1:])
        x.loc[0, "periods"] = 4
        with self.assertRaises(ValueError):
            ab.summarize(x)

    def test_cached_anchor_guard(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(ab.baseline(root, {}, {}), (None, None))
            run = ab.fr.reserve(
                root,
                "batch",
                dict(
                    base={},
                    routing=False,
                    script=ab.fr.sha(Path(ab.v.__file__)),
                    universe=77,
                ),
            )
            ab.fr.write(run / "sources.json", {"source": "frozen"})
            x = self.grid().query("arm=='P0'")
            pd.concat(
                [
                    x.assign(arm=k)
                    for k in ["price_14", "constrained_4family", "A", "B", "C", "D"]
                ]
            ).to_csv(run / "paths.csv", index=False)
            ab.fr.seal(run)
            self.assertEqual(ab.baseline(root, {}, {}), (None, None))
            with patch.object(ab.v, "check_baselines") as verify:
                a, _ = ab.baseline(root, {}, dict(source="frozen"))
                verify.assert_called_once()
                self.assertEqual(len(a), 600)
                self.assertEqual(set(a.arm), {"P0"})
            (run / "paths.csv").write_text("modified")
            with self.assertRaises(ValueError):
                ab.baseline(root, {}, dict(source="frozen"))
