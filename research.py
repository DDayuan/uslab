"""Monthly walk-forward research. The learned ranker never places an order."""
import numpy as np
import pandas as pd

from feeds import NAMES
from sessions import month_ends, review_dates, next_session

SYMS = list(NAMES)
STOCKS = SYMS[1:]
FEATURES = ["12−1 月相对动量", "半年相对收益", "偏离 200 日均线", "63 日年化波动", "距年内高点"]
COST = .0015
VERSION = "monthly-ridge-1.0"


def factors(adj):
    mom = adj.shift(21)/adj.shift(252)-1
    half = adj/adj.shift(126)-1
    rel = lambda frame: frame.sub(frame.SPY, axis=0)
    return np.stack([rel(mom), rel(half), adj/adj.rolling(200).mean()-1,
                     adj.pct_change().rolling(63).std()*np.sqrt(252), adj/adj.rolling(252).max()-1], axis=2)


def fit(past, current):
    """Train using only matured rows, with scaling fitted on that sample."""
    X = np.concatenate([u[1] for u in past])
    y = np.concatenate([u[2] for u in past])
    mu, sd = X.mean(0), X.std(0).clip(min=1e-8)
    Z = (X-mu)/sd
    b = np.linalg.solve(Z.T@Z+40*np.eye(Z.shape[1]), Z.T@(y-y.mean()))
    pred = y.mean()+((current-mu)/sd)@b
    return pred, {"rows":len(y), "beta":b.tolist(), "mean":mu.tolist(), "scale":sd.tolist(),
                  "intercept":float(y.mean()), "lastOutcome":past[-1][0]}


def rank(features, pred=None):
    # Two satellite slots. Score by relative momentum, then deterministic ticker order.
    eligible = (features[:,0]>0) & (features[:,1]>0) & (features[:,2]>0)
    score = features[:,0] if pred is None else pred
    order = np.argsort(-score, kind="stable")
    return [STOCKS[i] for i in order if eligible[i]][:2]


def weights(picks):
    return np.array([.90]+[.05 if t in picks else 0. for t in STOCKS])


def walk(adj, f):
    ix = adj.index
    values = adj.to_numpy()
    ends = [k for k in month_ends(ix) if k>=252]
    rows = []
    # Each label is close of next session -> close after third subsequent month-end.
    for j,k in enumerate(ends[:-3]):
        exit_idx = ends[j+3]+1
        if exit_idx >= len(ix):
            break
        gross = values[exit_idx]/values[k+1]
        rows.append((exit_idx, f[k,1:], gross[1:]-gross[0], k))
    logs, trades, errors = [], {}, []
    for k in sorted(set(ends+[len(ix)-1])):
        known = [row for row in rows if row[0] <= k][-60:]
        if len(known) < 36:
            continue
        x = f[k,1:]
        pred, model = fit(known,x)
        model["lastOutcome"] = str(ix[model["lastOutcome"]].date())
        model["signal"] = str(ix[k].date())
        model["preview"] = k not in ends
        model["rule"] = rank(x)
        model["shadow"] = rank(x,pred)
        model["prediction"] = dict(zip(STOCKS, pred.tolist()))
        logs.append(model)
        if k in ends and k+1 < len(ix):
            trades[k+1] = [weights(model["rule"]), weights(model["shadow"])]
            realized = next((r[2] for r in rows if r[3] == k), None)
            if realized is not None:
                errors.append([np.mean((pred-realized)**2), np.mean(realized**2)])
    if len(errors)<12:
        raise ValueError("已兑现的样本外月份不足")
    rmse = np.sqrt(np.mean(errors,axis=0))
    return logs, trades, {"months":len(errors), "rmse":rmse[0], "zero":rmse[1]}


def replay(cny, trades, cost=COST):
    """Mark to market before a close rebalance. Pay on actual risky notional moved."""
    start = min(trades)
    returns = cny.pct_change().to_numpy()
    w = np.zeros((3, len(SYMS)))
    nav = np.ones(3)
    turnover = np.zeros(3)
    path = [nav.copy()]
    for k in range(start,len(cny)):
        gross = 1+w@returns[k]
        nav *= gross
        w = w*(1+returns[k])/gross[:,None]
        if k in trades:
            benchmark = np.array([1.]+[0.]*len(STOCKS))
            target = np.vstack([*trades[k],benchmark])
            if k != start:  # buy and hold
                target[2] = w[2]
            # Solve post-fee NAV so a fully invested account cannot borrow fees.
            ratio = np.ones(3)
            for _ in range(6):
                change = np.abs(target*ratio[:,None]-w).sum(axis=1)
                ratio = 1-change*cost
            nav *= ratio
            turnover += change
            w = target
        path.append(nav.copy())
    series = pd.DataFrame(path,index=cny.index[start-1:],columns=["rule","shadow","spy"])
    years = (series.index[-1]-series.index[0]).days/365.2425
    stats = {}
    for j,(name,s) in enumerate(series.items()):
        stats[name] = {"cagr":s.iloc[-1]**(1/years)-1, "dd":(s/s.cummax()-1).min(),
                       "return":s.iloc[-1]-1, "turnover":turnover[j]/years}
    return series,stats


def build(adj, fx, info, rates):
    features = factors(adj)
    logs,trades,evaluation = walk(adj, features)
    last = logs[-1]
    cny = adj.mul(fx, axis=0)
    curves,perf = replay(cny, trades)
    _,expensive = replay(cny, trades, cost=.005)
    for key,v in perf.items():
        v["highCost"] = expensive[key]["cagr"]
    order = np.argsort(-features[-1,1:,0],kind="stable")
    chart = {"dates":[str(x.date()) for x in adj.index]}
    for j,t in enumerate(SYMS):
        a,s = adj[t],cny[t]
        one_year = s.pct_change(252).dropna()
        end = one_year.idxmin()
        chart[t] = (s/s.iloc[0]).round(7).tolist()
        info[t].update(name=NAMES[t], features=features[-1,j].tolist(),
                       ret6=a.iloc[-1]/a.iloc[-127]-1, ret12=a.iloc[-1]/a.iloc[-253]-1,
                       cny12=one_year.iloc[-1], worst=one_year.min(),
                       worstFrom=str(s.index[s.index.get_loc(end)-252].date()), worstTo=str(end.date()),
                       lossFreq=float((one_year<0).mean()), dd=(s/s.cummax()-1).min(),
                       rank=None if not j else int(np.where(order==j-1)[0][0])+1)
    dates = review_dates(last["signal"])
    return {"version":VERSION, "date":last["signal"], "fx":rates, "assets":info,
            "reviews":[{"asof":d, "trade":next_session(d)} for d in dates],
            "evaluation":evaluation, "model":last, "features":FEATURES, "fits":len(logs),
            "perf":perf, "history":chart, "curves":{"dates":[str(x.date()) for x in curves.index],
            **{k:s.round(7).tolist() for k,s in curves.items()}}}, logs
