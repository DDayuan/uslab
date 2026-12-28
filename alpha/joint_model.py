"""Offline annual fits for the four-family study. No allocations or live scoring."""
import hashlib

import lightgbm as lgb
import numpy as np
import pandas as pd

from .evaluate import PARAMS, ROUNDS, folds, labels
from .factors import BASE
from .families import FAMILY_COLS
from .signals import REPORTS, tracks


SHARED_VALUE = {'quality', 'growth', 'marginChange', 'prior_20d_ret'}


def _aligned(frame, ref):
    if not frame.index.equals(ref.index) or not frame.columns.equals(ref.columns):
        raise ValueError('misaligned sessions or tickers')
    return frame


def support(p, data):
    op = p['open']
    if not op.index.is_monotonic_increasing or not op.index.is_unique or not op.columns.is_unique:
        raise ValueError('invalid calendar or tickers')
    ok = pd.DataFrame(True, index=op.index, columns=op.columns)
    for name in ('open', 'close', 'high', 'low', 'volume'):
        v = _aligned(p[name], op)
        ok &= np.isfinite(v) & (v > 0)
    for name in BASE:
        ok &= np.isfinite(_aligned(data[name], op))
    return ok


def interaction(data, mask):
    """The marginal ranks each use their own available cross-section, including ties."""
    def centered(name):
        v = _aligned(data[name], mask)
        r = v.where(mask & np.isfinite(v)).rank(axis=1, method='average')
        n = r.count(axis=1)
        return r.sub((n + 1) / 2, axis=0).div(n.where(n >= 2), axis=0)
    return centered('own_pe_gap') * centered('idio_ret_60')


def audit_paths(trees, channels):
    """Check the entire root-to-leaf set, including ancestors above shared splits."""
    allowed = [set(group) for group in channels]
    paths = mixed = 0

    def walk(node, path):
        nonlocal paths
        if 'split_feature' not in node:
            if not any(path <= group for group in allowed):
                raise ValueError(f'forbidden interaction path {sorted(path)}')
            paths += 1
            return path
        branch = path | {node['split_feature']}
        return walk(node['left_child'], branch) | walk(node['right_child'], branch)

    for tree in trees:
        used = walk(tree['tree_structure'], set())
        mixed += int(not any(used <= group for group in allowed))
    return dict(trees=len(trees), paths=paths, mixed_branch_trees=mixed)


def _layout(model, extra):
    """Return a unique attribution owner and ordered permission groups for each input."""
    if (model == 'evolved_4family') != (extra is not None):
        raise ValueError('only evolved_4family accepts or requires an extra column')
    if model in ('price_14', 'legacy_dual'):
        # For the price control, group ROC20 with short returns and STD60 with risk.
        owners = {k: 'risk' if k in ('STD60', 'MAX20') else
                  'pullback_value' if k == 'ROC20' else 'trend' for k in BASE}
        return owners, []
    if model not in ('constrained_4family', 'unconstrained_4family', 'interaction', 'evolved_4family'):
        raise ValueError(model)
    owners = {name: family for family, cols in FAMILY_COLS.items() for name in cols}
    if len(owners) != 28 or sum(map(len, FAMILY_COLS.values())) != 28:
        raise ValueError('expected 28 distinct family columns')
    if model == 'unconstrained_4family':
        return owners, []
    groups = [[k for k, f in owners.items() if f != 'pullback_value' or k in SHARED_VALUE],
              [k for k, f in owners.items() if f != 'trend']]
    if model == 'interaction':
        owners['interaction'] = 'pullback_value'
        groups.append(['interaction'])
    if extra is not None:
        family, old = extra['family'], extra['replace']
        if family not in FAMILY_COLS or (old is not None and owners.get(old) != family):
            raise ValueError('invalid family replacement')
        if old is None:
            owners['evolved'] = family
            if family != 'pullback_value':
                groups[0].append('evolved')
            if family != 'trend':
                groups[1].append('evolved')
        else:
            # Keep both sampling order and every permission inherited from the old column.
            owners = {('evolved' if k == old else k): f for k, f in owners.items()}
            groups = [['evolved' if k == old else k for k in g] for g in groups]
    return owners, groups


def _training(op, common, train):
    # Resolve prices only for this fold's training labels. Never drop a ticker based
    # on execution availability. Remove a broken training cross-section for all arms.
    history = op.iloc[:train[-1] + 23]
    y = labels(history.where(np.isfinite(history) & (history > 0)), 20, 2).iloc[train]
    missing = common.iloc[train] & ~np.isfinite(y)
    incomplete = {str(d.date()): list(row.index[row].astype(str))
                  for d, row in missing.loc[missing.any(axis=1)].iterrows()}
    y.loc[missing.any(axis=1)] = np.nan
    return y, incomplete


def _score_fold(x, cols, owners, channels, params, y, mask, train, valid):
    target = y.where(mask.iloc[train])
    sd = target.std(axis=1, ddof=0)
    z = target.sub(target.mean(axis=1), axis=0).div(sd.where(sd > 0), axis=0)
    used = np.isfinite(z.to_numpy())
    if not used.any():
        raise ValueError('no defined training labels')
    dataset = lgb.Dataset(x[train][used], label=z.values[used], feature_name=cols)
    booster = lgb.train(params, dataset, num_boost_round=ROUNDS)
    dump = booster.dump_model()
    if dump['feature_names'] != cols:
        raise ValueError('changed feature order')
    evidence = audit_paths(dump['tree_info'], channels or [range(len(cols))])
    evidence.update(train_rows=int(used.sum()), train_days=int(used.any(axis=1).sum()),
                    model_sha256=hashlib.sha256(booster.model_to_string().encode()).hexdigest())
    rows, tickers = np.nonzero(mask.iloc[valid].to_numpy())
    dates = valid[rows]
    evidence.update(predicted_rows=len(rows), max_abs_error=None)
    if not len(rows):
        return (dates, tickers), {}, evidence
    v = x[dates, tickers]
    score = booster.predict(v, num_threads=params['num_threads'])
    shap = booster.predict(v, pred_contrib=True, num_threads=params['num_threads'])
    out = dict(score=score, bias=shap[:, -1])
    for family in FAMILY_COLS:
        indices = [i for i, name in enumerate(cols) if owners[name] == family]
        out[family] = shap[:, indices].sum(axis=1)
    if 'interaction' in cols:
        # Detail already included in pullback_value, never a fifth additive family.
        out['interaction'] = shap[:, cols.index('interaction')]
    error = np.abs(out['bias'] + sum(out[k] for k in FAMILY_COLS) - score)
    if not (error < 1e-9).all():
        raise ValueError('nonfinite or inconsistent family contributions')
    evidence['max_abs_error'] = float(error.max())
    return (dates, tickers), out, evidence


def predict(p, data, model, seed, control, days, extra=None):
    """Return full-panel validation scores, additive parts, and JSON audit evidence."""
    op = p['open']
    days = np.asarray(days)
    if (days.ndim != 1 or not len(days) or days.dtype.kind not in 'iu' or
            len(np.unique(days)) != len(days) or (days < 0).any() or (days >= len(op)).any()):
        raise ValueError('invalid validation positions')
    common = support(p, data)
    owners, groups = _layout(model, extra)
    data = dict(data)
    masks = {'joint': common}
    if model == 'legacy_dual':
        masks = {route: common & state for route, state in tracks(p).items()}
        for name in REPORTS:
            data[name] = data.get('legacy_' + name, data[name])
    if model == 'interaction':
        data['interaction'] = interaction(data, common)
    if extra is not None:
        data['evolved'] = extra['values']
    params = dict(PARAMS, seed=int(seed))
    if control:
        params.update(colsample_bytree=1., subsample=1., subsample_freq=0)
    channels = [[list(owners).index(k) for k in group] for group in groups]
    if channels:
        params['interaction_constraints'] = channels
    audit = dict(model=model, channels=groups, owners=owners, params=params,
                 rounds=ROUNDS, lightgbm=lgb.__version__, folds=[])
    results = {k: np.full(op.shape, np.nan) for k in ['score', 'bias', *FAMILY_COLS]}
    if model == 'interaction':
        results['interaction'] = np.full(op.shape, np.nan)
    if model == 'legacy_dual':
        results['reversal'] = np.full(op.shape, np.nan)

    splits = []
    for train, year in folds(op.index):
        valid = np.intersect1d(days, year)
        if not len(valid):
            continue
        if not len(train) or train[-1] + 45 >= year[0]:
            raise ValueError('invalid annual purge')
        y, incomplete = _training(op, common, train)
        splits.append((train, valid, y, dict(year=int(op.index.year[year[0]]),
                      train_end=int(train[-1]), validation_start=int(year[0]),
                      incomplete_labels=incomplete)))
    if sum(len(s[1]) for s in splits) != len(days):
        raise ValueError('validation outside annual folds')
    for route, mask in masks.items():
        route_owners = owners.copy()
        if route == 'reversal':
            route_owners.update(dict.fromkeys(REPORTS, 'pullback_value'))
        cols = list(route_owners)
        x = np.stack([_aligned(data[k], op).to_numpy(dtype=float) for k in cols], axis=-1)
        if np.isinf(x).any():
            raise ValueError('infinite model input')
        for train, valid, y, metadata in splits:
            where, values, evidence = _score_fold(x, cols, route_owners, channels, params,
                                                  y, mask, train, valid)
            audit['folds'].append(dict(**metadata, route=route, features=cols, **evidence))
            if route == 'reversal':
                if values:
                    results['reversal'][where] = values['score']
            else:
                for key, value in values.items():
                    results[key][where] = value
    frames = {k: pd.DataFrame(v, index=op.index, columns=op.columns) for k, v in results.items()}
    return frames.pop('score'), frames, audit
