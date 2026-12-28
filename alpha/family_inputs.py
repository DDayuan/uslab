"""Offline, receipt-checked research inputs. The model sees sessions through end only."""
import json
from unittest.mock import patch

import numpy as np
import pandas as pd

from cashroa import filings as cf
from discovery.collect import BASE as CACHE, readfile, urls
from discovery.panel import DAY, START
from events.collect import CACHE as SUBMISSIONS, OUT as EVENTS, filing_url
from events.panel import event_bounds
from factorlab import data as accounting
from fundamentals import data as statements
from sessions import calendar
from .data import ROOT, COVER, IND, SOURCE, sha, members, load
from .families import build_features
from .signals import REPORTS, align_reports


PANEL = SOURCE.parent / "panel.csv"
ARCHIVE = CACHE / DAY
EVENT_INPUTS = EVENTS / "inputs.json"
# Pin the inputs themselves, independent of any subsequent run's output directory.
PINS = {
    SOURCE: "e7cd93043edc5bb9fe92d968ed9e9954a407edb00c6588e0bac0ed52b2046641",
    COVER: "83de7f2c348ae6cc49d9db205e639adc8f754a7b0b2ecf585037fd4d85728c9f",
    IND: "c4db07a7d3154ca831b4197825bb42d928d13058a649dd359ee52ec191e4d147",
    EVENT_INPUTS: "1681e023558b5cd2eff2bc8b968fe9043e3f22d3f83033c4e9d30244dfa6db26",
}
FIELDS = REPORTS + ["salesYield"]


def daily_financials(history, close, splits):
    """Observe the latest period and latest available vintage, even when incomplete."""
    records = sorted(history, key=lambda x: (x["filed"], x["accession"]))
    best = None
    rows = []
    i = 0
    for day, price in close.items():
        signal = day.date().isoformat()
        while i < len(records) and records[i]["filed"] < signal:
            if best is None or records[i]["end"] >= best["end"]:
                best = records[i]
            i += 1
        row = {}
        if best is not None and "reason" not in best:
            row.update(quality=best["cfo"]/best["assets"], growth=best.get("growth"),
                       marginChange=best.get("marginChange"), filed=best["filed"],
                       end=best["end"], accession=best["accession"])
            if price > 0:
                units, issue = accounting.quote_units(price, splits, dict(best, signal=signal))
                row["unitIssue"] = issue
                if units:
                    capital = units[0]*units[1]
                    if best.get("net") is not None:
                        row["earningsYield"] = best["net"]/capital
                    if best.get("sales") is not None:
                        row["salesYield"] = best["sales"]/capital
                    if best.get("capex") is not None:
                        row["fcfYield"] = (best["cfo"]-best["capex"])/capital
        rows.append(row)
    frame = pd.DataFrame(rows, index=close.index, columns=FIELDS+["filed", "end", "accession", "unitIssue"])
    frame[FIELDS] = frame[FIELDS].astype(float)
    return frame


def release_windows(ticker, recent, schedule):
    """Only dated Item 2.02 releases with a complete post-acceptance session."""
    filings = recent.loc[recent.filingDate.between(START, str(schedule.index[-1].date())) &
                         recent.form.eq("8-K")].copy()
    filings = filings.loc[filings["items"].str.contains(r"(?:^|,)\s*2\.02\s*(?:,|$)", na=False)]
    windows = []
    for row in filings.sort_values(["acceptanceDateTime", "accessionNumber"]).itertuples():
        bounds = event_bounds(row.reportDate, row.filingDate, row.acceptanceDateTime, schedule)
        if bounds is not None:
            windows.append((ticker, *bounds))
    return windows


def _statements(ticker, cik, obj, end):
    """Feed the shared period matcher only this issuer's pre-cutoff facts."""
    for concept in obj["facts"]["us-gaap"].values():
        for unit, values in concept["units"].items():
            concept["units"][unit] = [r for r in values if r["filed"] < end]

    def source(path):
        if path.name != ticker + ".sec.json":
            raise ValueError("unexpected source")
        return obj

    # Same isolated, single-threaded reader used by discovery.panel.inputs.
    with patch.object(cf, "UNIVERSE", {ticker: (None, None, cik)}), \
            patch.object(cf, "read", source), patch.object(accounting, "read", source), \
            patch.object(statements, "read", source):
        history = cf.filings(ARCHIVE, ticker, end)
        statements.supplement(ARCHIVE, ticker, history)
    return history


def _verified(path, key, receipts, links):
    name = key + ".meta"
    if json.loads((path / name).read_bytes()) != receipts[name]:
        raise ValueError("changed receipt " + key)
    return json.loads(readfile(path, key, links))


def load_panel(end):
    if not START <= end <= DAY or not calendar().is_session(end):
        raise ValueError("invalid session boundary")
    for path, digest in PINS.items():
        if sha(path) != digest:
            raise ValueError("changed archive " + path.name)
    src = json.loads(SOURCE.read_bytes())
    events = json.loads(EVENT_INPUTS.read_bytes())
    if src["day"] != DAY or sha(PANEL) != src["panel"] or src["panel"] != events["sourcePanel"]:
        raise ValueError("inconsistent archived panel")
    u = members("tech").drop(columns=["first", "added"])
    if len(u) != 77 or u.industry.isna().any() or not u.submissions.all():
        raise ValueError("unverified archived cohort")
    p, audit = load(u, with_scale=True, batch=(end, ARCHIVE, src["inputs"]))
    ix = p["close"].index
    sch = calendar().schedule.loc[ix]
    raw = p["close"] / p["price_scale"]
    reports, windows, proof = {}, [], {}
    for t, member in u.iterrows():
        cik = int(member.cik)
        facts = _verified(ARCHIVE, t+".sec", src["inputs"], urls(t, cik, "sec"))
        history = _statements(t, cik, facts, end)
        chart = _verified(ARCHIVE, t+".y", src["inputs"], urls(t, cik, "y"))["chart"]["result"][0]
        # Archived prices and volumes use terminal share units. Later split ratios
        # only cancel that unit conversion, never enter the features as events.
        splits = statements._splits(chart, DAY)
        z = daily_financials(history, raw[t], splits)
        reports[t] = z
        obj = _verified(SUBMISSIONS, t, events["receipts"], [filing_url(cik)])
        if int(obj["cik"]) != cik:
            raise ValueError("wrong submissions CIK " + t)
        ready = release_windows(t, pd.DataFrame(obj["filings"]["recent"]), sch)
        windows.extend(ready)
        age = (ix - pd.to_datetime(z["end"])).dt.days
        proof[t] = dict(cik=cik, inputs={k:src["inputs"][t+"."+k+".meta"] for k in ("sa","y","sec")},
                        submissions=events["receipts"][t+".meta"], releases=len(ready),
                        max_period_age=int(age.max()) if age.notna().any() else None,
                        missing_units=int(z.unitIssue.notna().sum()),
                        observed_filings=z.accession.dropna().unique().tolist(),
                        split_dates=[d for d in splits if START <= d <= end])
    frame = pd.concat(reports, axis=1)
    financial = {k: frame.xs(k, axis=1, level=1) for k in FIELDS}
    data = build_features(p, u.industry, financial, windows)

    # The reference arm alone consumes archived month-end snapshots.
    old = pd.read_csv(PANEL, usecols=["signal", "t", "filed", *REPORTS])
    legacy = align_reports(old.loc[old.signal <= end], ix, u.index)
    data.update({"legacy_"+k: v for k, v in legacy.items()})
    receipts = dict(through=end, snapshot=DAY,
                    files={str(f.relative_to(ROOT)):h for f,h in {**PINS, PANEL:src["panel"]}.items()},
                    issuers=proof, missing_opens=int(audit.open.sum()),
                    coverage={k:int(v.notna().to_numpy().sum()) for k,v in data.items()})
    return p, u, data, receipts
