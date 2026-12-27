"""Run with python -m unittest discover -s tests -p test_discovery.py."""
import unittest
import numpy as np
import pandas as pd
from discovery.agent import prepare,score,OUT,GRID
from discovery.research import CUT,choose,data
from discovery.holdout import legs

class Contract(unittest.TestCase):
    def test_missing_calendar_month_is_not_compressed(self):
        frame=pd.DataFrame(dict(signal=["2024-01","2024-02","2024-03"],
                                t=["X","Y","X"],adj=[10,12,8],group="a",capital=5,
                                value=1,earningsYield=2,growth=.1,cashChange=.2))
        r=prepare(frame)
        self.assertTrue(np.isnan(r.r1.iloc[-1]))
        self.assertAlmostEqual(r.r2.iloc[-1],.2)
        self.assertTrue(np.isnan(r.r2.iloc[0]))

    def test_same_sector_only(self):
        a=pd.DataFrame(dict(signal="2022-01",t=list("ABCDE"),group=list("aaaab"),
                            r1=[3,3,1,9,8],value=[1,2,3,np.nan,2],capital=8,growth=1))
        params=dict(weak="r1",improve="growth")
        out=score(a,dict(params,**{"yield":"value"}))
        self.assertAlmostEqual(out.iloc[0],2.5/3*1/3*2/3)
        self.assertTrue(out.iloc[3:].isna().all())
        with self.assertRaises(ValueError):score(a,dict(params,**{"yield":"entry"}))

    def test_reject_future_labels(self):
        a=pd.DataFrame([dict(key="x",last="2025-01-02",stage="neutral",metric="rankIC",h=1,mean=.8)])
        with self.assertRaises(ValueError):choose(a,["x"])
        a["last"]="2024-10-01"
        self.assertEqual(choose(a,["x"]),"x")
        with self.assertRaises(ValueError):choose(a,["x","y"])

    def test_missing_held_price_stops_replay(self):
        ix=pd.to_datetime(["2025-01-02 09:30","2025-01-02 16:00"])
        p=pd.DataFrame({"X":[8.,10.],"Y":[9.,np.nan]},index=ix)
        w=pd.DataFrame({"X":[True],"Y":[False]},index=["2025-01-02"])
        self.assertAlmostEqual(legs(p,w)[0][2][-1],1.25)
        with self.assertRaises(ValueError):legs(p,~w)

@unittest.skipUnless((OUT/"sensitivity.csv").exists(),"requires local frozen data")
class Snapshot(unittest.TestCase):
    def test_batch(self):
        a,t,k=data(locked=True)
        self.assertEqual(len(t),len(GRID))
        self.assertEqual(k,"f04")
        self.assertEqual(a.t.nunique(),456)
        self.assertTrue((a.filed.isna()|(a.filed<a.signal)).all())
        self.assertTrue(a.loc[a.signal==a.signal.max(),"entry"].isna().all())
        self.assertTrue((pd.read_csv(OUT/"train_monthly.csv").exit<=CUT).all())
        held=pd.read_csv(OUT/"wide_monthly.csv")
        self.assertTrue((held.buy>CUT).all())
        self.assertEqual(set(t)&set(held.key),{k})
        self.assertTrue((held.exit>held.buy).all())
        self.assertTrue((held.exit<=a.signal.max()).all())

    def test_no_future_features(self):
        a,t,k=data(locked=True)
        earlier=a[a.signal<=CUT].copy()
        earlier["entry"]=np.nan
        np.testing.assert_allclose(score(prepare(earlier),t[k]["spec"]),earlier[k],atol=1e-12)

    def test_control_and_public_api(self):
        obs=pd.read_csv(OUT/"wide_scores.csv")
        keys=lambda k:set(map(tuple,obs.loc[obs.key==k,["signal","t"]].values))
        self.assertEqual(keys("weak"),keys("f04"))
        table=pd.read_csv(OUT/"sensitivity.csv")
        api=pd.read_csv(OUT/"original_api_metrics.csv")
        ref=api[(api.metric=="rankIC")&(api.stage=="neutral")]
        np.testing.assert_allclose(ref["mean"],table.loc[table["sample"]=="original_fine","mean"])
        np.testing.assert_allclose(table.loc[table["sample"]=="matched_coarse","avgNames"],
                                   table.loc[table["sample"]=="matched_fine","avgNames"])

    def test_net_and_drawdown(self):
        r=pd.read_csv(OUT/"portfolios.csv")
        paths=pd.read_csv(OUT/"nav.csv")
        for row in r.itertuples():
            nav=paths[row.key+"_"+str(row.cost)]
            self.assertAlmostEqual(row.dd,(1-nav/nav.cummax().clip(lower=1.)).max())
            self.assertAlmostEqual(row.gain,nav.iloc[-1]-1)
        self.assertTrue((r.pivot(index="key",columns="cost",values="gain").diff(axis=1).iloc[:,-1]<=0).all())
