"""Experimental rank predictors. Fit parameters from scratch for each decision date."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from audit import require
from cashroa.replay import CUT, NAMES
from tech.market import UNIVERSE
from .data import FACTORS

PENALTIES = 10. ** np.arange(-4, 3)
SEEDS = (0, 1, 2)
WIDTH, STEPS, LR = 8, 100, .01
MODELS = {
    "cash": "单因子 · 现金资产回报率",
    "ridge": "岭回归 · 11 因子",
    "bend": "岭回归 · 加入两端距离",
    "peer": "岭回归 · 加入同行均值",
    "mlp": "全连接神经网络",
    "gnn": "图神经网络 · 同行",
    "shuffle": "图神经网络 · 打乱同行",
}


def ranks(a):
    """Average ties. The smallest and largest untied observations map to -1 and +1."""
    if len(a) < 2:
        raise ValueError("截面不足")
    r = pd.DataFrame(a).rank(method="average").to_numpy()
    return (r - (len(a) + 1) / 2) * (2 / (len(a) - 1))


def ic(x, y):
    a, b = ranks(np.column_stack([x, y])).T
    scale = np.linalg.norm(a) * np.linalg.norm(b)
    return float((a @ b) / scale) if scale else np.nan


def mean_graph(labels):
    arr = np.asarray(labels)
    mask = (arr[:, None] == arr[None, :]) & ~np.eye(len(arr), dtype=bool)
    return mask / np.maximum(mask.sum(axis=1, keepdims=True), 1)


def partial_ic(pred, realized, controls):
    pair = ranks(np.column_stack([pred, realized]))
    residuals = pair - controls @ np.linalg.lstsq(controls, pair, rcond=None)[0]
    norms = np.linalg.norm(residuals, axis=0)
    if np.isclose(norms, 0).any():
        return np.nan
    return float(residuals[:, 0] @ residuals[:, 1] / norms.prod())


def labels_for(names, seed=None):
    groups = [UNIVERSE[t][1] for t in NAMES]
    if seed is not None:
        groups = np.random.default_rng(seed).permutation(groups)
    perm = dict(zip(NAMES, groups))
    return [perm[t] for t in names]


def top_gap(prediction, returns, n=5):
    cut = np.sort(prediction)[-n]
    above, tied = prediction > cut, prediction == cut
    basket = (returns[above].sum() + returns[tied].mean() * (n - above.sum())) / n
    return float(basket - returns.mean())


@dataclass
class Frame:
    signal: str
    entry: str
    exit: str
    names: list
    actual: np.ndarray
    spy: float
    y: np.ndarray
    x: dict


def frames(df, h):
    result = []
    valid = df.common & df[f"exit{h}"].notna()
    for day, d in df.loc[valid].groupby("signal", sort=True):
        names = d.t.tolist()
        require(len(names) > 5 and d[f"exit{h}"].nunique() == 1, "截面不足或期限不一致")
        z = ranks(d[list(FACTORS)])
        y = d[f"r{h}"].to_numpy()
        peer = mean_graph(labels_for(names)) @ z
        x = {"ridge": z, "bend": np.column_stack([z, abs(z)]),
             "peer": np.column_stack([z, peer]), "mlp": np.column_stack([z, np.zeros_like(z)])}
        for s in SEEDS:
            g = mean_graph(labels_for(names, s))
            x[f"shuffle{s}"] = np.column_stack([z, g @ z])
        result.append(Frame(day, d.trade.iloc[0], d[f"exit{h}"].iloc[0], names, y,
                            d[f"spy{h}"].iloc[0], ranks(y).ravel(), x))
    return result


def past(samples, signal):
    return [f for f in samples if f.exit <= signal and f.signal < signal]


def train_arrays(history, key):
    return np.vstack([f.x[key] for f in history]), np.concatenate([f.y for f in history])


def ridge_grid(x, y, query):
    """Grid predictions. Means/intercept fitted on training observations only."""
    centered = x - x.mean(axis=0)
    gram = centered.T @ centered / len(x)
    cov = centered.T @ (y - y.mean()) / len(x)
    weights = np.stack([np.linalg.solve(gram + lam * np.eye(len(cov)), cov) for lam in PENALTIES])
    return (query - x.mean(axis=0)) @ weights.T + y.mean()


def ridge(history, test, key):
    validation = []
    for validation_frame in history:
        train = past(history, validation_frame.signal)
        if train:
            pred = ridge_grid(*train_arrays(train, key), validation_frame.x[key])
            validation.append(((pred - validation_frame.y[:, None])**2).mean(axis=0))
    require(validation, "缺少已到期的内层验证期")
    best = np.argmin(np.mean(validation, axis=0))
    prediction = ridge_grid(*train_arrays(history, key), test.x[key])[:, best]
    return prediction, PENALTIES[best]


def grad(x, y, w, bias, v, intercept):
    hidden = np.tanh(x @ w + bias)
    residual = hidden @ v + intercept - y
    delta = 2 * residual / len(y)
    dz = delta[:, None] * v[None, :] * (1 - hidden**2)
    return [x.T @ dz, dz.sum(axis=0), hidden.T @ delta, np.array([delta.sum()])]


def neural(x, y, query, seed):
    """H=tanh([X || A X]W+b), prediction=Hv+c. A=0 ablates all messages."""
    rng = np.random.default_rng(seed)
    params = [rng.standard_normal((x.shape[1], WIDTH)) / np.sqrt(x.shape[1]),
              np.zeros(WIDTH), rng.standard_normal(WIDTH) / np.sqrt(WIDTH), np.zeros(1)]
    m, v = ([np.zeros_like(p) for p in params] for _ in range(2))
    for i in range(1, STEPS + 1):
        for j, g in enumerate(grad(x, y, *params)):
            m[j] = .9 * m[j] + .1 * g
            v[j] = .999 * v[j] + .001 * g**2
            params[j] -= LR * (m[j] / (1 - .9**i)) / (np.sqrt(v[j] / (1 - .999**i)) + 1.e-8)
    w, bias, head, shift = params
    return np.tanh(query @ w + bias) @ head + shift


def evaluate(df, h):
    samples = frames(df, h)
    out = []
    for test in samples:
        if test.entry <= CUT:
            continue
        history = past(samples, test.signal)
        last = max(f.exit for f in history)
        require(last <= test.signal < test.entry < test.exit, "标签穿越")
        exposures = df.loc[df.signal == test.signal].set_index("t").loc[test.names]
        sector = pd.get_dummies(exposures.group, dtype=float).to_numpy()
        controls = np.column_stack([sector, ranks(exposures[["beta", "vol", "size"]])])
        def record(key, pred, seed=None, lam=None):
            require(np.isfinite(pred).all(), "非有限值")
            gap = top_gap(pred, test.actual)
            out.append(dict(months=h, signal=test.signal, entry=test.entry, exit=test.exit,
                            lastTrainingExit=last, trainMonths=len(history), n=len(test.y),
                            model=key, seed=seed, penalty=lam, ic=ic(pred, test.actual),
                            sectorIC=partial_ic(pred, test.actual, sector),
                            partialIC=partial_ic(pred, test.actual, controls),
                            betaGap=top_gap(pred, exposures.beta.to_numpy()),
                            residualDim=len(pred)-np.linalg.matrix_rank(controls),
                            mse=np.mean((test.y-pred)**2), zeroMSE=np.mean(test.y**2),
                            poolGap=gap, spyGap=gap + test.actual.mean() - test.spy))
        record("cash", test.x["ridge"][:, list(FACTORS).index("cash_roa")])
        for key in ("ridge", "bend", "peer"):
            pred, lam = ridge(history, test, key)
            record(key, pred, lam=lam)
        for seed in SEEDS:
            for model, key in [("mlp", "mlp"), ("gnn", "peer"), ("shuffle", f"shuffle{seed}")]:
                pred = neural(*train_arrays(history, key), test.x[key], seed)
                record(model, pred, seed)
    return pd.DataFrame(out)
