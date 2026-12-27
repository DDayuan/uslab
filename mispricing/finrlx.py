"""Import only the pinned upstream engine, with its external downloader disabled."""
import importlib.util,sys,types,hashlib
from pathlib import Path
import pandas as pd
import numpy as np
import bt
HERE=Path(__file__).resolve().parent
OUT=HERE/"output"
src=HERE.parent/"cache/finrlx/backtest_engine.py"
if hashlib.sha256(src.read_bytes()).hexdigest()!="0db265436ba9816d4b07b6834c080f467314abd18ab8c451c7e5cd39eaaa46a0":
    raise RuntimeError("Unexpected FinRL-X revision")
def offline(*args,**kwargs):raise RuntimeError("External data disabled")
stub=types.ModuleType("src.data.data_fetcher")
stub.fetch_price_data=offline
sys.modules[stub.__name__]=stub
spec=importlib.util.spec_from_file_location("offline_finrlx",src)
lib=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=lib
spec.loader.exec_module(lib)

class Monthly(lib.BacktestEngine):
    def _create_bt_strategy(self,name,weights):
        return bt.Strategy(name,[bt.algos.RunOnDate(*self.entries),bt.algos.WeighTarget(weights.loc[self.entries]),bt.algos.Rebalance()])
    def _get_benchmark_metrics(self,*args,**kwargs):
        return {}

def run():
    px=pd.read_csv(OUT/"prices.csv",index_col=0,parse_dates=True)
    if px.isna().any().any() or not px.index.is_unique or not (px>0).all().all():raise ValueError("bad prices")
    summary=[]
    for k in ("fall","cheap","resilient"):
        w=pd.read_csv(OUT/(k+".csv"),index_col=0,parse_dates=True)
        if not w.index.isin(px.index).all() or not w.columns.equals(px.columns) or not w.index.is_unique:raise ValueError("missing date or name")
        if not np.isfinite(w.values).all() or (w<0).any().any() or not np.isclose(w.sum(axis=1).values[:,None],[0,1]).any(axis=1).all():raise ValueError("bad weights")
        cfg=lib.BacktestConfig(start_date=str(px.index[0].date()),end_date=str(px.index[-1].date()),rebalance_freq="M",transaction_cost=0.,benchmark_tickers=[],integer_positions=False)
        engine=Monthly(cfg)
        engine.entries=w.index
        res=engine.run_backtest(k,px.copy(),w.copy())
        raw=res.portfolio_values.reindex(px.index)
        # Upstream trims leading cash. Never fill a gap after the first investment.
        first=w.index[w.sum(axis=1)>0][0]
        if raw.loc[first:].isna().any() or not np.allclose(raw.loc[:first].dropna(),cfg.initial_capital):
            raise ValueError("unexplained missing NAV or pre-entry return")
        raw.loc[raw.index<first]=cfg.initial_capital
        nav=raw/raw.iloc[0]
        ref=pd.read_csv(OUT/(k+"_check.csv"),index_col=0,parse_dates=True).iloc[:,0]
        if not nav.index.equals(ref.index):raise ValueError("calendar mismatch")
        np.testing.assert_allclose(nav,ref,rtol=1e-8,atol=1e-9)
        nav.to_csv(OUT/(k+"_finrlx.csv"))
        summary.append(dict(rule=k,days=len(nav),maxGap=(nav-ref).abs().max(),gain=nav.iloc[-1]-1,drawdown=(1-nav/nav.cummax()).max()))
    print(pd.DataFrame(summary))
    pd.DataFrame(summary).to_csv(OUT/"verified.csv",index=False)
if __name__=="__main__":run()
