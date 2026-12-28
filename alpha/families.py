"""Pure session-by-ticker features for the registered four-family experiment."""
import numpy as np
import pandas as pd

from sessions import month_ends
from .factors import BASE, features
from .signals import REPORTS


FAMILY_COLS = {
    "trend": [k for k in BASE if k not in ("ROC20", "STD60", "MAX20")] +
             ["idio_ret_60", "frog_id_60", "overnight_intraday_60"],
    "pullback_value": ["prior_20d_ret", "pullback_vol_ratio", "reclaim_20",
                       "quality", "growth", "marginChange",
                       "own_pe_gap", "own_ps_gap", "own_pfcf_gap"],
    "event": ["ear_8k", "days_since_8k"],
    "risk": ["ivol_60", "downside_vol_60", "MAX20"],
}


def support(p, data):
    op = p['open']
    if not op.index.is_monotonic_increasing or not op.index.is_unique or not op.columns.is_unique:
        raise ValueError('invalid calendar or tickers')
    ok = pd.DataFrame(True, index=op.index, columns=op.columns)
    for name in ('open', 'close', 'high', 'low', 'volume'):
        v = p[name]
        if not v.index.equals(op.index) or not v.columns.equals(op.columns):
            raise ValueError('misaligned prices')
        ok &= np.isfinite(v) & (v > 0)
    for name in BASE:
        if not data[name].index.equals(op.index) or not data[name].columns.equals(op.columns):
            raise ValueError('misaligned features')
        ok &= np.isfinite(data[name])
    return ok


def peer_return(r, industry, eligible):
    """Equal-weight return of other eligible members of the same subindustry."""
    valid = r.where(eligible)
    groups = valid.T.groupby(industry)
    count = groups.transform("count").T - valid.notna().astype(int)
    total = groups.transform("sum").T - valid.where(valid.notna(), 0.)
    return total / count.where(count > 0)


def own_gap(yields):
    """Prior month-end median multiple relative to today's multiple."""
    multiple = 1 / yields.where(yields > 0)
    history = multiple.iloc[month_ends(multiple.index)].expanding(min_periods=2).median()
    # Reindex before lagging. A new month-end enters only on the following session.
    return history.reindex(multiple.index, method="ffill").shift() / multiple - 1


def event_features(close, industry, eligible, windows):
    """Activate from ready close. A later unpriced event supersedes a priced one."""
    ear = pd.DataFrame(np.nan, index=close.index, columns=close.columns)
    age = ear.copy()
    peers = {t: industry.index[(industry == group) & (industry.index != t)]
             for t, group in industry.items()}
    for t, before, ready in sorted(windows, key=lambda x: x[2]):
        if not 0 <= before < ready < len(close):
            raise ValueError("event out of bounds")
        ret = close.iloc[ready] / close.iloc[before] - 1
        others = ret.where(eligible.iloc[ready]).loc[peers[t]]
        stop = min(ready + 61, len(close))
        j = close.columns.get_loc(t)
        ear.iloc[ready:stop, j] = ret[t] - others.mean()
        age.iloc[ready:stop, j] = np.arange(stop-ready)
    return ear, age


def build_features(p, industry, financial, windows):
    c, o, h, l, v = (p[k] for k in ("close", "open", "high", "low", "volume"))
    base = features(p)
    data = {k: base[k] for k in BASE}
    data.update({k: financial[k] for k in REPORTS})
    eligible = support(p, data)
    r = c / c.shift() - 1
    peer = peer_return(r, industry, eligible)
    residual = r - peer
    relative = (np.log1p(r) - np.log1p(peer)).rolling(60).sum()
    overnight = np.log(o / c.shift())
    intraday = np.log(c / o)
    down = (r < 0).astype(float).where(r.notna())
    n = down.rolling(20).sum()
    down_mean = (v * down).rolling(20).sum() / n.where(n > 0)
    floor = l.rolling(20).min()
    spread = h.rolling(20).max() - floor
    ear, age = event_features(c, industry, eligible, windows)
    data.update(
        idio_ret_60=relative,
        frog_id_60=-np.sign(relative) * np.sign(residual).rolling(60).mean(),
        overnight_intraday_60=(overnight-intraday).rolling(60).sum(),
        prior_20d_ret=c/c.shift(20)-1,
        pullback_vol_ratio=down_mean.mask(n.eq(0), 0.) / v.rolling(60).mean(),
        reclaim_20=(c-floor) / spread.where(spread > 0),
        own_pe_gap=own_gap(financial["earningsYield"]),
        own_ps_gap=own_gap(financial["salesYield"]),
        own_pfcf_gap=own_gap(financial["fcfYield"]),
        ear_8k=ear,
        days_since_8k=age,
        ivol_60=residual.rolling(60).std(ddof=1),
        downside_vol_60=np.sqrt(np.minimum(r, 0.).pow(2).rolling(60).mean()),
    )
    for key, frame in data.items():
        if not (frame.index.equals(c.index) and frame.columns.equals(c.columns)):
            raise ValueError("misaligned " + key)
        if np.isinf(frame.values).any():
            raise ValueError("infinite " + key)
    return data
