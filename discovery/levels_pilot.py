"""Exploratory monthly price levels, frozen 2026-12-18 batch. No trading."""
import json
import pandas as pd
from audit import dates
from .collect import BASE,readfile,urls
from .agent import OUT,fingerprint

def main():
    if fingerprint(OUT/"panel.csv")!=json.loads((OUT/"sources.json").read_bytes())["panel"]:
        raise ValueError("panel checksum")
    d=pd.read_csv(OUT/"panel.csv",usecols=["signal","trade","entry","t","adj"]).dropna()
    c=pd.read_csv(OUT/"coverage.csv").set_index("t")
    series={}
    for t in d.t.unique():
        a=json.loads(readfile(BASE/OUT.name,t+".y",urls(t,int(c.at[t,"cik"]),"y")))["chart"]["result"][0]
        series[t]=pd.Series(a["indicators"]["adjclose"][0]["adjclose"],index=dates(a["timestamp"],"America/New_York"))
    prices=pd.DataFrame(series).sort_index().loc["2022-03-07":OUT.name]
    p=prices.shift(1)
    low=p.rolling(60).min()
    high=p.rolling(60).max()
    vol=p.pct_change(fill_method=None).rolling(60).std()
    blocks=[]
    groups=list(d.groupby("signal"))
    for (s,g),(_,n) in zip(groups,groups[1:]):
        if s<"2024-12-31":continue
        g=g.set_index("t")
        n=n.set_index("t")
        start,end=g.trade.iloc[0],n.trade.iloc[0]
        assert s<start<end and (prices.loc[s,g.index]/g.adj-1).abs().max()<1e-8
        z=g.join(pd.DataFrame(dict(low=low.loc[s],high=high.loc[s],vol=vol.loc[s]))).dropna().copy()
        z["near"]=(z.adj>=z.low)&(z.adj<=z.low*(1+z.vol))
        z["breakout"]=z.adj>z.high
        z["ret"]=n.entry.reindex(z.index)/z.entry-1
        path=prices.loc[start:end,z.index].iloc[:-1]
        if path.isna().any().any() or z.ret.isna().any():raise ValueError("missing holding period")
        z["mae"]=pd.concat([path.min()/z.entry-1,z.ret],axis=1).min(axis=1).clip(upper=0)
        z["sector"]=c.sector
        z["excess"]=z.ret-z.groupby("sector").ret.transform("mean")
        for k in ["all","near","breakout"]:
            a=z if k=="all" else z[z[k]]
            blocks.append(dict(start=start,end=end,key=k,n=len(a),ret=a.ret.mean(),mae=a.mae.mean(),excess=a.excess.mean()))
    m=pd.DataFrame(blocks)
    m.to_csv(OUT/"levels_pilot.csv",index=False)
    for k,q in m.groupby("key"):
        x=q.excess.dropna()
        print(k,len(x),q.n.sum(),q[["ret","mae","excess"]].mean().round(5).tolist(),(x>0).sum(),x.groupby(x.index.map(lambda i:m.at[i,"start"][:4])).mean().round(5).tolist())
if __name__=="__main__":main()
