import json
import unittest

import numpy as np
import pandas as pd

from . import joint_model as jm
from .evaluate import fit, labels
from .factors import BASE
from .families import FAMILY_COLS
from .signals import REPORTS


class JointModelTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(102)
        ix = pd.DatetimeIndex([d for y in (2022, 2023, 2024)
                               for d in pd.bdate_range(f'{y}-03-01', periods=100)])
        self.days = np.array([200, 220, 240])
        def noise():
            return pd.DataFrame(rng.normal(size=(300, 12)), index=ix, columns=list('ABCDEFGHIJKL'))
        op = np.exp(.01 * noise().cumsum())
        self.p = {k: op.copy() for k in ('open', 'close', 'high', 'low', 'volume')}
        cols = dict.fromkeys([*BASE, *REPORTS, *(k for group in FAMILY_COLS.values() for k in group)])
        self.data = {name: noise() for name in cols}
        self.data['ear_8k'].iloc[:, :] = np.nan
        # Known relationship in synthetic data makes any cross-channel path observable.
        y = labels(op, 20, 2)
        self.data['idio_ret_60'] = self.data['own_pe_gap'] * np.sign(y)
        self.data['ROC60'] = y
        self.data['ROC20'].iloc[200, 0] = np.nan
        self.data['quality'].iloc[220, 1] = np.nan

    def predict(self, model, **opts):
        return jm.predict(self.p, self.data, model, 42, False, self.days, **opts)

    def test_rank_product_uses_separate_counts_and_excludes_ties_outside_pool(self):
        d = dict(own_pe_gap=pd.DataFrame([[1, 1, 3, 0], [1, np.nan, np.nan, 2]]),
                 idio_ret_60=pd.DataFrame([[2, np.nan, 1, 0], [1, 3, 2, 0]]))
        mask = pd.DataFrame([[True, True, True, False]] * 2)
        out = jm.interaction(d, mask)
        np.testing.assert_allclose(out, [[-1/24, np.nan, -1/12, np.nan], [np.nan] * 4])

    def test_audit_checks_paths_and_separately_counts_mixed_branches(self):
        leaf = {'leaf_value': 0}
        def node(i, left=leaf, right=leaf):
            return dict(split_feature=i, left_child=left, right_child=right)
        def inspect(tree):
            return jm.audit_paths([dict(tree_structure=tree)], [[0, 1], [0, 2], [3]])
        self.assertEqual(inspect(node(0, node(1), node(2)))['mixed_branch_trees'], 1)
        self.assertEqual(inspect(node(3, node(3)))['paths'], 3)
        for bad in (node(1, node(0, node(2))), node(3, node(0))):
            with self.assertRaises(ValueError):
                inspect(bad)

    def test_shared_mask_attribution_and_visible_interaction(self):
        self.p['volume'].iloc[240, 2] = 0
        expected = pd.DataFrame(False, index=self.p['open'].index, columns=self.p['open'].columns)
        expected.iloc[self.days] = True
        expected.iloc[200, 0] = expected.iloc[240, 2] = False
        for m in ('price_14', 'unconstrained_4family', 'constrained_4family', 'interaction'):
            with self.subTest(m):
                score, parts, audit = self.predict(m)
                json.dumps(audit, allow_nan=False)
                pd.testing.assert_frame_equal(score.notna(), expected)
                total = parts['bias'] + sum(parts[k] for k in FAMILY_COLS)
                np.testing.assert_allclose(total, score, atol=1e-9, rtol=0)
                self.assertEqual('interaction' in parts, m == 'interaction')
                fold = audit['folds'][0]
                self.assertGreater(fold['paths'], 0)
                self.assertLess(fold['max_abs_error'], 1e-9)
                if m == 'interaction':
                    self.assertEqual(audit['channels'][-1], ['interaction'])
                    self.assertTrue((parts['interaction'].abs() > 0).any().any())

    def test_purge_after_slice_and_no_future_dependency(self):
        score, _, audit = self.predict('constrained_4family')
        self.assertEqual(audit['folds'][0]['train_end'], 154)
        for x in self.data.values():
            x.iloc[155:200] *= -1000
            x.iloc[241:] *= -1000
        self.p['open'].iloc[177:] *= 10
        self.days = self.days[1:]
        after, _, _ = self.predict('constrained_4family')
        pd.testing.assert_frame_equal(score.iloc[self.days], after.iloc[self.days], check_exact=True)
        self.days = np.array([190])
        with self.assertRaises(ValueError):
            self.predict('price_14')

    def test_incomplete_training_dates_excluded_before_route_split(self):
        self.p['open'].iloc[72, 0] = np.nan
        _, _, audit = self.predict('legacy_dual')
        bad = {str(self.p['open'].index[i].date()): ['A'] for i in (50, 70)}
        self.assertEqual(len(audit['folds']), 2)
        for fold in audit['folds']:
            self.assertEqual(fold['incomplete_labels'], bad)

    def test_legacy_matches_original_two_fits(self):
        self.data['legacy_quality'] = labels(self.p['open'], 20, 2) * 10
        self.data['quality'] = -self.data['legacy_quality']
        score, parts, _ = self.predict('legacy_dual')
        op = self.p['open']
        y = labels(op, 20, 2).to_numpy()
        past = op.shift(1) / op.shift(21) - 1
        for route, cols, frame in [(past > 0, BASE, score),
                                   (past < 0, [*BASE, *REPORTS], parts['reversal'])]:
            x = np.stack([self.data['legacy_quality' if k == 'quality' else k].values
                          for k in cols], axis=-1)
            mask = route.values & np.isfinite(x[:, :, :14]).all(axis=2)
            expected = fit(x, y, np.arange(155), self.days, support=mask)
            np.testing.assert_allclose(frame.iloc[self.days], expected, rtol=0, atol=1e-12)
        self.assertFalse((score.notna() & parts['reversal'].notna()).any().any())

    def test_replacement_keeps_shared_permissions_and_owning_family(self):
        extra = dict(family='pullback_value', replace='growth', values=self.data['growth'])
        score, parts, audit = self.predict('evolved_4family', extra=extra)
        parent, original, _ = self.predict('constrained_4family')
        pd.testing.assert_frame_equal(score, parent, check_exact=True)
        pd.testing.assert_frame_equal(parts['pullback_value'], original['pullback_value'])
        for channel in audit['channels']:
            self.assertIn('evolved', channel)
            self.assertNotIn('growth', channel)
        extra.update(replace=None)
        _, _, audit = self.predict('evolved_4family', extra=extra)
        self.assertNotIn('evolved', audit['channels'][0])
        self.assertIn('evolved', audit['channels'][1])
        extra.update(replace='MAX20')
        with self.assertRaises(ValueError):
            self.predict('evolved_4family', extra=extra)
        with self.assertRaises(ValueError):
            self.predict('interaction', extra=extra)

    def test_unsampled_control_and_alignment(self):
        score = jm.predict(self.p, self.data, 'price_14', 42, True, self.days)[0]
        other = jm.predict(self.p, self.data, 'price_14', 46, True, self.days)[0]
        pd.testing.assert_frame_equal(score, other, check_exact=True)
        self.data['ROC20'] = self.data['ROC20'].iloc[:, ::-1]
        with self.assertRaises(ValueError):
            self.predict('price_14')
