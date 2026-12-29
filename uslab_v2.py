"""Offline USLab V2, run from DDayuan/uslab at fb1f006 with its original environment."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))

import hashlib
import zipfile
from datetime import datetime, timezone
from unittest.mock import patch

import lightgbm as lgb
import numpy as np
import pandas as pd

from alpha import family_inputs as fi
from alpha import family_run as fr
from alpha import regime_2026 as reg
from alpha.diagnostics import measure
from alpha.evaluate import PARAMS, ROUNDS, folds, ic, summarize
from alpha.families import FAMILY_COLS, peer_return, support
from alpha.joint_model import _training, predict
from sessions import month_ends

FAM = {
    k: [("idio_pos_diff_60" if f == "frog_id_60" else f) for f in v]
    for k, v in FAMILY_COLS.items()
}
FAM["risk"] = ["ivol_60", "downside_vol_60", "STD60", "MAX20"]
OWNER = {f: k for k, items in FAM.items() for f in items}
ARMS = {"A": (False, False), "B": (False, True), "C": (True, False), "D": (True, True)}
RUNS = [(i, False) for i in fr.SEEDS] + [(42, True)]
METRICS = [
    "gain",
    "pool_gain",
    "net_ir",
    "dd",
    "rank_ic",
    "neutral_ic",
    "tail_loss_rate_15pct",
    "turnover",
]


def check(cond, message):
    if not cond:
        raise ValueError(message)


def preflight():
    daily = reg.CACHE / "daily" / reg.END / "verified.json"
    paths = [*fi.PINS, fi.PANEL, daily]
    paths += [
        fr.BATCH / d / "complete.json" for d in ("discovery", "proposal", "internal")
    ]
    paths += [fi.ARCHIVE, fi.SUBMISSIONS, fr.ROOT / "alpha/results/2026/median.csv"]
    absent = [str(p.relative_to(fr.ROOT)) for p in paths if not p.exists()]
    if absent:
        raise FileNotFoundError("Missing offline inputs:\n" + "\n".join(absent))
    for p, h in {**fi.PINS, daily: reg.RECEIPT}.items():
        check(fi.sha(p) == h, f"Changed receipt: {p}")


def centered(a):
    a = a.where(np.isfinite(a))
    n = a.count(axis=1)
    return (
        a.rank(axis=1, method="average")
        .sub((n + 1) / 2, axis=0)
        .div(n.where(n >= 5), axis=0)
    )


def rolling_gap(y):
    mult = 1 / y.where(y > 0)
    hist = mult.iloc[month_ends(y.index)].rolling(36, min_periods=12).median()
    return hist.reindex(y.index, method="ffill").shift() / mult - 1


def load():
    preflight()
    # The historical builder computes salesYield but does not keep it in its return value.
    # Capture it without changing V1's inputs, config, hashes or archived features.
    old = fi.build_features
    captured = []

    def observe(p, industry, fin, windows):
        captured.append(fin["salesYield"].copy())
        return old(p, industry, fin, windows)

    with patch.object(fi, "build_features", observe):
        p, u, d, op, _, proof = reg.inputs()
    check(len(captured) == 1 and len(u) == 77, "Unexpected cohort or financial panel")
    return p, u.industry, d, op, captured[0], proof


def features(p, industry, d, sales):
    ok = support(p, d)
    r = p["close"] / p["close"].shift() - 1
    residual = r - peer_return(r, industry, ok)
    raw = dict(d)
    raw["idio_pos_diff_60"] = np.sign(residual).rolling(60, min_periods=60).mean()
    for k, y in zip(
        ["own_pe_gap", "own_ps_gap", "own_pfcf_gap"],
        [d["earningsYield"], sales, d["fcfYield"]],
        strict=True,
    ):
        raw[k] = rolling_gap(y)
    check(len(OWNER) == 29, "wrong columns")
    return ok, {k: centered(raw[k].where(ok)) for k in OWNER}, r.rolling(60).std(ddof=1)


def targets(op, ok, vol, tr):
    y, bad = _training(op, ok, tr)
    s = vol.iloc[tr].where(ok.iloc[tr])
    raw = y.where(ok.iloc[tr])
    valid = np.isfinite(s) & s.gt(0)
    # No silent fallback, no dropping a stock on account of its future return.
    missing = raw.notna() & ~valid
    raw = raw.where(valid)
    s = s.where(raw.notna())
    floor = s.quantile(0.10, axis=1)
    scale = s.clip(lower=floor, axis=0)
    a = centered(raw)
    c = centered(raw.sub(raw.mean(axis=1), axis=0) / scale)
    check(a.notna().equals(c.notna()), "Unequal training samples")
    check(
        not (y.where(ok.iloc[tr]).notna().any(axis=1) & ~a.notna().any(axis=1)).any(),
        "Lost complete signal dates",
    )
    return (a, c), dict(
        incomplete_labels=bad,
        missing_vol={
            str(day.date()): list(row.index[row])
            for day, row in missing[missing.any(axis=1)].iterrows()
        },
    )


def select(x, tr, target):
    # One shared selection per training fold, frozen before fitting A-D.
    z = {k: f.iloc[tr].where(target.notna()) for k, f in x.items()}
    priority = {}
    for k, f in z.items():
        t = summarize(ic(f, target), 20)["hac_t"]
        priority[k] = abs(t) if t is not None and np.isfinite(t) else None
    kept = []
    dropped = {}
    pairs = []
    for fam, cols in FAM.items():
        chosen = []
        for k in sorted(cols, key=lambda k: -(priority[k] or 0.0)):
            for prev in chosen:
                daily = ic(z[k], z[prev])
                rho = daily.abs().mean()
                pairs.append([fam, k, prev, rho, int(daily.count())])
                if fam != "risk" and rho >= 0.70:
                    dropped[k] = prev
                    break
            else:
                chosen.append(k)
        kept.extend(k for k in cols if k in chosen)
    check(all(k in kept for k in FAM["risk"]), "Risk set changed")
    return kept, dict(hac_abs_t=priority, drop=dropped, comparisons=pairs)


def train_fold(X, y, V, names, seed, control, lock):
    pars = dict(
        PARAMS,
        seed=seed,
        max_depth=2,
        num_leaves=4,
        min_data_in_leaf=300,
        monotone_constraints=[-int(lock and OWNER[k] == "risk") for k in names],
    )
    if control:
        pars.update(colsample_bytree=1.0, subsample=1.0, subsample_freq=0)
    model = lgb.train(
        pars, lgb.Dataset(X, label=y, feature_name=names), num_boost_round=ROUNDS
    )

    def score(z, **kw):
        return model.predict(z, num_threads=pars["num_threads"], **kw)

    pred = score(V)
    contrib = score(V, pred_contrib=True)
    parts = {
        fam: contrib[:, [i for i, k in enumerate(names) if OWNER[k] == fam]].sum(axis=1)
        for fam in FAM
    }
    error = float(np.max(np.abs(sum(parts.values()) + contrib[:, -1] - pred)))
    check(error < 1e-9 and np.isfinite(pred).all(), "Prediction or SHAP mismatch")
    up = {}
    for k in FAM["risk"]:
        sample = V.copy()
        j = names.index(k)
        sample[:, j] = -0.5
        low = score(sample)
        sample[:, j] = 0.5
        high = score(sample)
        up[k] = int((high - low > 1e-12).sum())
        if lock:
            check(up[k] == 0, "Monotone check failed: " + k)
    return pred, dict(
        shap_error=error,
        mean_abs_family_contribution={
            k: float(np.mean(abs(v))) for k, v in parts.items()
        },
        up=up,
        model_hash=hashlib.sha256(model.model_to_string().encode()).hexdigest(),
        params=pars,
    )


def windows(ix, op):
    spans = reg.period_days(op.index)
    for key in ["discovery", "internal"]:
        a, b = fr.PERIODS[key]
        spans[key] = np.flatnonzero((ix >= a) & (ix <= b))[:-25]
    check(
        all(len(d) > 19 and d[-1] < len(ix) for d in spans.values()),
        "Incomplete windows",
    )
    return spans


def score_all(p, industry, d, sales, days, out):
    ok, x, vol = features(p, industry, d, sales)
    op = p["open"]
    scores = {(a, s, c): np.full(op.shape, np.nan) for a in ARMS for s, c in RUNS}
    audits = []
    for tr, year in folds(op.index):
        va = np.intersect1d(days, year)
        if not len(va):
            continue
        check(
            tr[-1] + 45 < year[0] and tr[-1] + 22 < va[0],
            "Forecast horizon overlaps validation",
        )
        labels2, evidence = targets(op, ok, vol, tr)
        cols, pruning = select(x, tr, labels2[1])
        used = labels2[0].notna().values
        vi, vj = np.nonzero(ok.iloc[va].values)
        X = np.column_stack([x[k].values[tr][used] for k in cols])
        V = np.column_stack([x[k].values[va[vi], vj] for k in cols])
        meta = dict(
            year=int(op.index[va[0]].year),
            features=cols,
            selection=pruning,
            rows=len(X),
            signals=used.any(axis=1).sum(),
            end=str(op.index[tr[-1]].date()),
            settled=str(op.index[tr[-1] + 22].date()),
            start=str(op.index[va[0]].date()),
            x_sha256=hashlib.sha256(X.tobytes()).hexdigest(),
            fits=[],
            **evidence,
        )
        print(meta["year"], len(X), "rows", len(cols), "columns", flush=True)
        for (a, s, c), dest in scores.items():
            adj, lock = ARMS[a]
            pred, audit = train_fold(
                X, labels2[int(adj)].values[used], V, cols, s, c, lock
            )
            dest[va[vi], vj] = pred
            meta["fits"].append(dict(arm=a, seed=s, control=c, **audit))
        audits.append(meta)
    fr.write(out / "audit.json", audits)
    return {
        k: pd.DataFrame(v, index=op.index, columns=op.columns)
        for k, v in scores.items()
    }


def evaluate(pred, op, ok, industry, spans, tag, offsets):
    rows = []
    for name, days in spans.items():
        price = op if name in reg.ANCHORS else tag["earlier"]
        full = None
        if 0 not in offsets:
            baseline, *_ = measure(pred, price, days, industry, 2, ok)
            full = {
                k: baseline[k]
                for k in ("rank_ic", "neutral_ic", "days", "icir", "hac_t", "ic_hit")
            }
        for j in offsets:
            m, *_ = measure(pred, price, days[j:], industry, 2, ok)
            if full is None:
                full = {
                    k: m[k]
                    for k in (
                        "rank_ic",
                        "neutral_ic",
                        "days",
                        "icir",
                        "hac_t",
                        "ic_hit",
                    )
                }
            # Daily IC has no rebalance offset.
            m.update(full)
            rows.append(
                dict(
                    window=name,
                    offset=j,
                    arm=tag["arm"],
                    seed=tag["seed"],
                    control=tag["control"],
                    **m,
                )
            )
    return rows


def check_baselines(raw):
    keys = ["periods", "gain", "dd", "rank_ic", "net_ir", "tail_loss_rate_15pct"]
    base = raw[(raw.offset == 0) & (~raw.control)]
    for window in ["internal", "discovery"]:
        old = pd.read_csv(fr.BATCH / window / "metrics.csv")
        old = (
            old[old.model.isin([fr.PRICE, fr.B]) & ~old.control & old.delay.eq(2)]
            .set_index(["model", "seed"])
            .sort_index()
        )
        new = base[base.window.eq(window)].set_index(["arm", "seed"]).sort_index()
        check(
            len(old) == 10 and old.index.tolist() == new.index.tolist(),
            "Archived baseline roster",
        )
        np.testing.assert_allclose(new[keys], old[keys], rtol=0, atol=1e-9)
    ref = pd.read_csv(fr.ROOT / "alpha/results/2026/median.csv")
    ref = ref.query("arm=='baseline'").set_index("window")
    med = base[base.arm.eq(fr.B)].groupby("window")[keys].median()
    np.testing.assert_allclose(med.loc[ref.index, keys], ref[keys], rtol=0, atol=1e-9)
    line = pd.read_csv(
        fr.ROOT / "alpha/results/2026/comparison.csv", encoding="utf-8-sig"
    ).iloc[:, 0:10]
    line = line[line.iloc[:, 0] == "全池量价14项"].iloc[0]
    for j, w in enumerate(["H1", "H2", "YTD"]):
        observed = (
            base[(base.arm == fr.PRICE) & (base.window == w)][["gain", "dd", "rank_ic"]]
            .median()
            .values
        )
        np.testing.assert_allclose(
            observed * [100, 100, 1],
            line.iloc[1 + 3 * j : 4 + 3 * j].to_numpy(float),
            rtol=0,
            atol=0.0000051,
        )


def report(raw, out):
    idx = ["window", "arm", "control", "seed"]
    g = raw.groupby(idx)
    per_seed = g[METRICS].median()
    per_seed["gain_iqr"] = g.gain.quantile(0.75) - g.gain.quantile(0.25)
    per_seed["worst_dd"] = g.dd.max()
    per_seed["min_periods"] = g.periods.min()
    per_seed["max_periods"] = g.periods.max()
    summary = per_seed.groupby(level=[0, 1, 2]).median()
    raw.to_csv(out / "paths.csv", index=False)
    summary.to_csv(out / "summary.csv")
    paired = []
    for ctrl in (True, False):

        def pick(a):
            return raw[(raw.arm == a) & (raw.control == ctrl)].set_index(
                ["window", "seed", "offset"]
            )[METRICS]

        for a, b in [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")] + [
            (base, k) for base in [fr.PRICE, fr.B] for k in ARMS
        ]:
            x = pick(b) - pick(a)
            for w, z in x.groupby(level="window"):
                paired.append(
                    dict(
                        window=w,
                        delta=b + " minus " + a,
                        control=ctrl,
                        n=len(z),
                        net_wins=int((z.gain > 0).sum()),
                        dd_smaller=int((z.dd < 0).sum()),
                        **z.median().to_dict(),
                    )
                )
    pd.DataFrame(paired).to_csv(out / "paired.csv", index=False)
    print(summary.xs(False, level="control").round(5).to_string(), flush=True)


def main():
    if "--check" in sys.argv:
        preflight()
        print("Receipt preflight passed. Full content validation runs before fitting.")
        return
    p, ind, data, op, sales, proof = load()
    ok = support(p, data)
    spans = windows(ok.index, op)
    days = np.unique(np.concatenate(list(spans.values())))
    out = fr.reserve(
        fr.ROOT / "alpha/output/families_v2",
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
        dict(
            script=fi.sha(Path(__file__)),
            base=fr.configuration(),
            arms=ARMS,
            universe=77,
            known_history="2026",
            routing=False,
            promoted=False,
            report="research only",
        ),
    )
    print("Output:", out, flush=True)
    fr.write(out / "sources.json", proof)

    def metrics(pred, a, s, c, offsets):
        return evaluate(
            pred,
            op,
            ok,
            ind,
            spans,
            dict(arm=a, seed=s, control=c, earlier=p["open"]),
            offsets,
        )

    rows = []
    prior = {}
    for name in (fr.PRICE, fr.B):
        for seed, ctrl in RUNS:
            pred, _, _ = predict(p, data, name, seed, ctrl, days)
            prior[name, seed, ctrl] = pred
            rows += metrics(pred, name, seed, ctrl, [0])
    check_baselines(pd.DataFrame(rows))
    print("V1 offset 0 verified. Fitting A-D.", flush=True)
    scores = score_all(p, ind, data, sales, days, out)
    for key, pred in {**prior, **scores}.items():
        print("Evaluating", *key, flush=True)
        rows += metrics(pred, *key, range(1 if key in prior else 0, 20))
    result = pd.DataFrame(rows)
    check(
        len(result) == 3600
        and not result.duplicated(["window", "arm", "seed", "control", "offset"]).any(),
        "Path grid incomplete",
    )
    report(result, out)
    fr.seal(out)
    dest = out.with_suffix(".zip")
    with zipfile.ZipFile(dest, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name in [
            "paths.csv",
            "paired.csv",
            "summary.csv",
            "audit.json",
            "lock.json",
            "complete.json",
        ]:
            z.write(out / name, name)
    print("Share this research result only:", dest)


if __name__ == "__main__":
    main()
