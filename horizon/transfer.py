"""Realized short holding periods of the ORIGINAL monthly strategy, including interim rebalances."""
import pandas as pd
from feeds import read,digest
from audit import require
from fundamentals.research import HERE

def windows(folder=HERE/"output"):
    f=read(folder/"manifest.json")
    for filename in ["nav.csv","research.json"]:
        require(digest((folder/filename).read_bytes())==f["outputs"][filename],"A 快照有变化")
    r=read(folder/"research.json")
    nav=pd.read_csv(folder/"nav.csv",index_col="date")
    dates=r["trades"]
    rows=[]
    for h in [1,2,3]:
        for i in range(len(dates)-h):
            begin,end=dates[i],dates[i+h]
            leg=nav.loc[begin:end,["三条件 · 5 家","25 家等权","SPY"]]
            stock,pool,spy=(leg.iloc[-1]/leg.iloc[0]-1).values
            path=leg.iloc[:,0]
            rows.append(dict(start=begin,end=end,h=h,strategy=stock,pool=pool,spy=spy,
                             premium=stock-pool,dd=(1-path/path.cummax()).max(),separate=i%h==0))
    return pd.DataFrame(rows)
