"""Paired full-pool price_14 experiment. No live scoring, downloads or tuning."""

import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

import uslab_v2 as v
from alpha import family_run as fr
from alpha import joint_model as jm
from alpha.factors import BASE

CAPACITY = dict(max_depth=2, num_leaves=4, min_data_in_leaf=300)
KEY = ["window", "control", "seed", "offset"]
FIELDS = [
    "gain",
    "dd",
    "net_ir",
    "rank_ic",
    "neutral_ic",
    "tail_loss_rate_15pct",
    "turnover",
]


def fit(p, data, days, seed, control, arm):
    v.check(arm in ("P0", "P1"), "unexpected arm")
    params = dict(jm.PARAMS)
    if arm == "P1":
        params.update(CAPACITY)
    # Use the very same price_14 code for raw inputs, within-date z-score,
    # incomplete outcomes, annual purge, training and attribution in both arms.
    with patch.object(jm, "PARAMS", params):
        scores, _, audit = jm.predict(p, data, fr.PRICE, seed, control, days)
    v.check(list(audit["owners"]) == list(BASE) and len(BASE) == 14, "feature drift")
    v.check(
        not audit["channels"] and all(f["route"] == "joint" for f in audit["folds"]),
        "routing",
    )
    return scores, audit


def run_arms(p, industry, data, op, arm_names):
    spans = v.windows(p["open"].index, op)
    days = np.unique(np.concatenate(list(spans.values())))
    ok = jm.support(p, data)
    rows = []
    audit = []
    for arm in arm_names:
        for seed, control in v.RUNS:
            print(arm, seed, "full" if control else "sampled", flush=True)
            scores, a = fit(p, data, days, seed, control, arm)
            v.check(
                scores.iloc[days].notna().equals(ok.iloc[days]),
                "prediction coverage mismatch",
            )
            audit.append(dict(arm=arm, seed=seed, control=control, training=a))
            tag = dict(arm=arm, seed=seed, control=control, earlier=p["open"])
            rows.extend(v.evaluate(scores, op, ok, industry, spans, tag, range(20)))
    return pd.DataFrame(rows), audit


def baseline(root, config, proof):
    """Use only an intact batch made by this exact runner, environment and archive."""
    for marker in sorted(root.glob("*/complete.json"), reverse=True):
        folder = marker.parent
        lock = fr.read(folder / "lock.json")
        if (
            lock.get("script") != fr.sha(Path(v.__file__))
            or lock.get("base") != config
            or lock.get("universe") != 77
            or lock.get("routing") is not False
        ):
            continue
        digest = fr.verify(folder)
        if fr.read(folder / "sources.json") != fr.clean(proof):
            continue
        rows = pd.read_csv(folder / "paths.csv", float_precision="round_trip")
        v.check(len(rows) == 3600, "Incomplete prior V2 batch")
        v.check_baselines(rows[rows.arm.isin([fr.B, fr.PRICE])])
        price = rows.loc[rows.arm.eq(fr.PRICE)].copy()
        price["arm"] = "P0"
        return price, dict(batch=folder.name, sha256=digest)
    return None, None


def summarize(raw):
    """Both paths must be present, including the no-subsampling control."""
    windows = ["discovery", "internal", "H1", "H2", "YTD"]
    expected = {(w, c, s, o) for w in windows for s, c in v.RUNS for o in range(20)}
    v.check(len(raw) == 2 * len(expected), "Wrong grid size")
    arms = {}
    for key in ["P0", "P1"]:
        x = raw[raw.arm.eq(key)].set_index(KEY).sort_index()
        v.check(
            x.index.is_unique and set(x.index) == expected, "Missing or duplicate paths"
        )
        arms[key] = x
    a, b = arms["P0"], arms["P1"]
    for k in ["periods", "start", "end", "days"]:
        v.check(a[k].equals(b[k]), "Mismatched " + k)
    np.testing.assert_allclose(a.pool_gain, b.pool_gain, atol=1e-12, rtol=0)
    paired = b[FIELDS] - a[FIELDS]
    delta = paired.groupby(level=["window", "control"]).median()
    delta["return_wins"] = paired.gain.gt(0).groupby(level=["window", "control"]).sum()
    delta["smaller_drawdowns"] = (
        paired.dd.lt(0).groupby(level=["window", "control"]).sum()
    )
    delta["pairs"] = paired.groupby(level=["window", "control"]).size()
    grouped = raw.groupby(["window", "control", "arm", "seed"])
    per_seed = grouped[FIELDS + ["pool_gain"]].median()
    per_seed["gain_iqr"] = grouped.gain.quantile(0.75) - grouped.gain.quantile(0.25)
    per_seed["worst_dd"] = grouped.dd.max()
    per_seed["min_periods"] = grouped.periods.min()
    per_seed["max_periods"] = grouped.periods.max()
    summary = per_seed.groupby(level=["window", "control", "arm"]).median()
    return summary, delta, paired


def main():
    p, industry, data, op, _, proof = v.load()
    config = fr.configuration()
    anchor, source = baseline(fr.ROOT / "alpha/output/families_v2", config, proof)
    arms = ["P1"] if anchor is not None else ["P0", "P1"]
    print("P0:", source or "No matching sealed run. Fit original price_14.", flush=True)
    lock = dict(
        base=config,
        universe=77,
        features=list(BASE),
        label="within-date return z-score",
        capacity=CAPACITY,
        prior=source,
        script=fr.sha(Path(__file__)),
        runner=fr.sha(Path(v.__file__)),
        promoted=False,
        known_history="2026",
    )
    out = fr.reserve(
        fr.ROOT / "alpha/output/price14_capacity",
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
        lock,
    )
    print(out, flush=True)
    fr.write(out / "sources.json", proof)
    raw, audit = run_arms(p, industry, data, op, arms)
    if anchor is not None:
        raw = pd.concat([anchor, raw], ignore_index=True)
    else:
        # Compare re-fitted P0 to the archived original at the original offset.
        for window in ("discovery", "internal"):
            metrics = pd.read_csv(fr.BATCH / window / "metrics.csv")
            orig = (
                metrics[metrics.model.eq(fr.PRICE) & metrics.delay.eq(2)]
                .set_index(["control", "seed"])
                .sort_index()
            )
            refit = (
                raw[raw.arm.eq("P0") & raw.window.eq(window) & raw.offset.eq(0)]
                .set_index(["control", "seed"])
                .sort_index()
            )
            v.check(orig.index.equals(refit.index), "Wrong P0 roster")
            np.testing.assert_allclose(orig[FIELDS], refit[FIELDS], rtol=0, atol=1e-9)
    summary, delta, paired = summarize(raw)
    fr.write(out / "audit.json", audit)
    raw.to_csv(out / "paths.csv", index=False)
    summary.to_csv(out / "summary.csv")
    delta.to_csv(out / "P1_minus_P0.csv")
    paired.to_csv(out / "pairs.csv")
    fr.seal(out)
    dest = out.with_suffix(".zip")
    with zipfile.ZipFile(dest, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name in [
            "paths.csv",
            "summary.csv",
            "P1_minus_P0.csv",
            "pairs.csv",
            "audit.json",
            "lock.json",
            "complete.json",
        ]:
            z.write(out / name, name)
    print(
        summary.xs(False, level="control")[
            ["gain", "dd", "net_ir", "rank_ic", "min_periods", "max_periods"]
        ]
        .round(5)
        .to_string()
    )
    print("Paired P1 minus P0 (dd < 0 means smaller drawdown)")
    print(
        delta.xs(False, level="control")[
            ["gain", "dd", "net_ir", "rank_ic", "return_wins", "pairs"]
        ]
        .round(5)
        .to_string()
    )
    print("Result ZIP:", dest)


if __name__ == "__main__":
    main()
