"""U.S. cash equity calendar including shortened sessions."""
from functools import lru_cache

import exchange_calendars as xc
import pandas as pd
from feeds import now


@lru_cache
def calendar():
    return xc.get_calendar("XNYS")


def completed(clock=None):
    ts = pd.Timestamp(clock or now()).tz_convert("UTC")
    schedule = calendar().schedule
    if not schedule.open.iloc[0] <= ts < schedule.close.iloc[-1]:
        raise ValueError("交易日历覆盖不足，请先更新")
    # The exact close immediately expires yesterday's plan, even if the feed lags.
    return schedule.index[schedule.close.searchsorted(ts, side="right")-1].date().isoformat()


def next_session(day):
    return str(calendar().next_session(day).date())


def month_ends(index):
    return [k for k,d in enumerate(index) if calendar().next_session(d).month != d.month]


def review_dates(day, count=3):
    d = pd.Timestamp(day)
    dates = calendar().schedule.index
    return [str(x.date()) for x in dates[(dates >= d) & (dates < d + pd.Timedelta(days=135))]
            if calendar().next_session(x).month != x.month][:count]
