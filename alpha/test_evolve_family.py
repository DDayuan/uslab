"""Synthetic panels and a local-model stub. No GPU or holdout files."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from . import evolve_family as ef


class TestFamilyProposal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.days = pd.bdate_range("2024-01-02", periods=40)
        self.support = pd.DataFrame(True, index=self.days, columns=range(12))
        self.data = {}
        self.diagnosis = dict(end="2024-02-26", signal_end=str(self.days[-26].date()), target_family="risk", trap_profile={},
                              family_blame={}, delay_decay={}, yearly_stability=[])
        self.review = dict(delay_decay="late entry", value_or_crowding="crowded",
                           split_or_scale="changing units")
        self.formula = "rank(ivol_60)+rank(downside_vol_60)"
        rng = np.random.default_rng(42)
        for group in ef.FAMILY_COLS.values():
            for name in group:
                self.data[name] = (self.support * rng.permutation(12)).astype(float)

    def propose(self):
        with patch.object(ef, "_server") as server:
            ask = server.return_value.__enter__.return_value
            ask.side_effect = [self.formula, json.dumps(self.review)]
            record = ef.propose(self.diagnosis, self.data, self.support, self.folder)
        self.assertFalse(record["promoted"])
        self.assertEqual(json.loads((self.folder / "result.json").read_bytes()), record)
        return record

    def test_future_data_and_nested_wrong_dates_never_dispatched(self):
        with patch.object(ef, "_server") as server:
            for changes in (dict(end="2025-07-01"), dict(trap_profile={"exit": "2026-01-04"}),
                            dict(yearly_stability=[{"year": 2026}])):
                with self.assertRaisesRegex(ValueError, "discovery"):
                    ef.propose(self.diagnosis | changes, self.data, self.support, self.folder)
            self.support.index = pd.bdate_range("2025-06-02", periods=40)
            with self.assertRaisesRegex(ValueError, "discovery"):
                ef.propose(self.diagnosis, self.data, self.support, self.folder)
            server.assert_not_called()

    def test_nested_dependencies_and_scalar_operators_disallowed(self):
        for formula in ("rank(ivol_60)+mean(ear_8k,5)", "rank(ivol_60)+rank(own_pe_gap)",
                        "rank(earningsYield)+rank(MAX20)", "rank(ivol_60)+2",
                        "rank(ivol_60)/rank(MAX20)", "mean(MAX20,253)+rank(ivol_60)",
                        "rank(" * 10 + "MAX20" + ")" * 10 + "+rank(ivol_60)"):
            with self.subTest(expr=formula), self.assertRaises(ValueError):
                ef.compile_formula("risk", formula)

    def test_new_field_is_not_allowed_to_replace_shared_field(self):
        self.diagnosis["target_family"] = "pullback_value"
        # The aggregate ordering is exactly quality, even though the second input
        # is only available to the pullback channel.
        self.formula = "rank(quality)+sign(own_pe_gap)"
        self.data["own_pe_gap"] = self.data["growth"] + 1
        decision = self.propose()
        self.assertEqual(decision["replace"], "quality")
        self.assertFalse(decision["accepted"])
        with self.assertRaises(ValueError):
            ef.materialize(dict(decision, accepted=True), self.data)

    def test_undefined_autocorrelation_and_missing_reference_reject(self):
        self.data["ivol_60"][:] = np.nan
        decision = self.propose()
        self.assertFalse(decision["accepted"])
        self.assertIsNone(decision["gates"]["autocorrelation_5"])

    def test_unmeasurable_family_similarity_rejects_even_if_persistent(self):
        self.data["MAX20"][:] = np.nan
        decision = self.propose()
        self.assertIsNone(decision["gates"]["family_mean_abs_rank_corr"]["MAX20"])
        self.assertFalse(decision["accepted"])

    def test_five_day_reversals_do_not_pass(self):
        for k in ("ivol_60", "downside_vol_60"):
            self.data[k].iloc[::2] *= -1
        decision = self.propose()
        self.assertLess(decision["gates"]["autocorrelation_5"], 0)
        self.assertFalse(decision["accepted"])

    def test_no_target_is_not_a_trial(self):
        self.diagnosis["target_family"] = None
        self.diagnosis["trap_profile"] = {"missing": np.nan}
        with patch.object(ef, "_server") as server:
            record = ef.propose(self.diagnosis, self.data, self.support, self.folder)
        self.assertFalse(record["accepted"])
        self.assertFalse(record["promoted"])
        history = json.loads((self.folder / "history.json").read_bytes())
        self.assertIsNone(history[0]["trap_profile"]["missing"])
        server.assert_not_called()

    def test_unsettled_days_cannot_influence_screen(self):
        self.diagnosis['signal_end']=str(self.days[-26].date())
        result=self.propose()
        self.assertEqual(result['gates']['autocorrelation_days'],10)

    def test_single_trial_review_and_rebuild(self):
        self.support.iloc[:, 0] = False
        decision = self.propose()
        self.assertTrue(decision["accepted"])
        self.assertEqual(decision["red_team"], self.review)
        self.assertAlmostEqual(decision["gates"]["autocorrelation_5"], 1.)
        expected = sum(self.data[k].where(self.support).rank(axis=1, pct=True)
                       for k in ("ivol_60", "downside_vol_60"))
        pd.testing.assert_frame_equal(ef.materialize(decision, self.data, self.support), expected)
        self.assertTrue((self.folder / "history.json").exists())
        with self.assertRaises(FileExistsError):
            self.propose()

    def test_replacement_uses_absolute_daily_correlation(self):
        self.formula = "-rank(MAX20)+sign(ivol_60)"
        self.data["ivol_60"] = self.data["ivol_60"] + 1
        decision = self.propose()
        self.assertTrue(decision["accepted"])
        self.assertEqual(decision["replace"], "MAX20")

    def test_missing_independent_objection_never_accepted(self):
        del self.review["delay_decay"]
        self.assertFalse(self.propose()["accepted"])

    def test_unverified_weights_do_not_launch_process(self):
        with patch.object(ef, "digest", return_value="wrong"), patch.object(ef.subprocess, "Popen") as proc:
            with self.assertRaisesRegex(ValueError, "hash"):
                ef.propose(self.diagnosis, self.data, self.support, self.folder)
        proc.assert_not_called()

    def test_server_is_stopped_even_if_answer_truncated(self):
        with (patch.object(ef, "digest", return_value=ef.MODELS[ef.MODEL]),
              patch.object(ef.subprocess, "Popen") as proc,
              patch.object(ef.http.client, "HTTPConnection") as http):
            proc.return_value.poll.return_value = None
            response = http.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.side_effect = [b'{"status":"ok"}', b'{"choices":[{"finish_reason":"length"}]}']
            with self.assertRaisesRegex(ValueError, "incomplete"):
                with ef._server(self.folder) as ask:
                    ask("test", "hypothesis")
            self.assertEqual(http.call_args.args[0], "127.0.0.1")
            proc.return_value.terminate.assert_called_once()
            proc.return_value.wait.assert_called_once()
