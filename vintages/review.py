"""Historical close-of-day review queue for every stock, no automatic orders."""
import pandas as pd
from .daily import DEST,market,OUT,DAY,verify,UNIVERSE
from sessions import calendar

def main():
    r=pd.read_csv(OUT/"quarterly.csv")
    r=r[(r.metric=="eps")&(r.period=="Current Quarter")].copy()
    r["available"]=pd.to_datetime(r.usableFrom).astype("datetime64[ns]")
    rows=[]
    for t in UNIVERSE:
        p=market(t).loc["2023-03-31":DAY]
        v=p[p.reclaim.eq(True)|p.breakout.eq(True)].copy()
        v["event"]="breakout"
        v.loc[v.volumeBreak.eq(True),"event"]="volumeBreak"
        v.loc[v.reclaim.eq(True),"event"]="reclaim"
        v["t"]=t
        v["day"]=v.day.astype("datetime64[ns]")
        fields=["available","date","target","change","count","countChanged","comparison","status","commit"]
        v=pd.merge_asof(v.sort_values("day"),r[r.t==t][fields].sort_values("available"),left_on="day",right_on="available",direction="backward")
        verify((v.available.isna()|(v.available<=v.day)).all(),"future revision")
        v["reviewAfterClose"]=v.day
        v["earliestOpen"]=[calendar().next_session(s) for s in v.day]
        rows.append(v[["t","reviewAfterClose","event","earliestOpen","adj","floor60","ceiling60","volume","priorMedianVolume"]+fields])
    out=pd.concat(rows).sort_values(["reviewAfterClose","t"])
    DEST.mkdir(exist_ok=True)
    out.to_csv(DEST/"reviews.csv",index=False)
    print(len(out),out.reviewAfterClose.max(),out.event.value_counts().to_dict())
if __name__=="__main__":main()
