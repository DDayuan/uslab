from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,skipUnless
from unittest.mock import patch,Mock
import numpy as np
import pandas as pd
from feeds import read,digest
from risklab import alpaca
from risklab.sources import stitch
from risklab.risk import exposure,NAMES
from risklab.ranking import design
from horizon.model import EIGHT

OUT=Path(__file__).resolve().parents[1]/"risklab"/"output"/"20261219T120508111705"/"base"

class InputTests(TestCase):
    def test_check_only_skips_models(self):
        from risklab import run
        with patch("sys.argv",["risklab.run","--batch","20261219T120508111705","--check-only"]), \
             patch("risklab.sources.filings",side_effect=AssertionError("unexpected filings")), \
             patch("risklab.sources.confirm",return_value={"status":"SIP 核验通过","start":"test","end":"test","symbols":34}) as confirm, \
             patch("risklab.risk.evaluate",side_effect=AssertionError("unexpected risk model")), \
             patch("risklab.ranking.study",side_effect=AssertionError("unexpected ranking")), \
             patch("builtins.print") as output:
            if not (run.STORE/"20261219T120508111705"/"manifest.json").exists():
                self.skipTest("需要本机归档行情")
            run.main()
            confirm.assert_called_once()
            self.assertTrue(confirm.call_args.args[1])
            self.assertEqual(confirm.call_args.args[0].shape[1],34)
            output.assert_called_with("Alpaca SIP OK","test","to","test",34,"symbols")

    def test_sip(self):
        ref=pd.DataFrame({"SPY":[100.,102.]},index=pd.to_datetime(["2024-02-01","2024-02-02"]))
        a,b=[dict(t=str(day.date())+"T05:00:00Z",c=x,l=x-1,h=x+1,v=10) for day,x in ref.SPY.items()]
        one=Mock(status_code=200)
        two=Mock(status_code=200)
        one.json.return_value=dict(bars={"SPY":[a]},next_page_token="cursor")
        two.json.return_value=dict(bars={"SPY":[b]},next_page_token=None)
        session=Mock()
        session.get.side_effect=[one,two]
        with TemporaryDirectory() as tmp:
            v=alpaca.fetch(session,("key1234","secret1234"),ref.index,ref.columns,Path(tmp))
            for p in Path(tmp).glob("*"):
                self.assertNotIn("secret1234",p.read_text("utf8"))
        self.assertEqual(alpaca.crosscheck(v,ref),[])
        for call in session.get.call_args_list:
            self.assertEqual(call.args[0],"https://data.alpaca.markets/v2/stocks/bars")
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertEqual(call.kwargs["params"]["feed"],"sip")
        ref.iloc[-1,0]=106.
        self.assertEqual(len(alpaca.crosscheck(v,ref)),1)
        with self.assertRaises(ValueError):alpaca.crosscheck({"SPY":[a,a]},ref)
    def test_no_credential(self):
        with patch.dict("os.environ",{},clear=True),patch("requests.Session") as session:
            self.assertIsNone(alpaca.keys())
            self.assertIn("未连接",alpaca.confirm(None)["status"])
            session.assert_not_called()
        with patch.dict("os.environ",{"APCA_API_KEY_ID":"user@example.org","APCA_API_SECRET_KEY":"abc"}):
            with self.assertRaises(ValueError):alpaca.keys()
    def test_overlap(self):
        ix=pd.date_range("2024-02-01",periods=6)
        a=pd.DataFrame(dict(c=2.,a=3.),index=ix)
        self.assertEqual(stitch(a.iloc[:-1],a.iloc[1:],ix,"T")[1],4)
        bad=a.copy()
        bad.iloc[3,0]=4
        with self.assertRaises(ValueError):stitch(a,bad,ix,"T")
        with self.assertRaises(ValueError):stitch(a,a.drop(index=ix[2]),ix,"T")
    def test_no_future_exposure(self):
        days=pd.bdate_range("2023-01-03",periods=120)
        rng=np.random.default_rng(1)
        prices=pd.DataFrame(np.exp(rng.normal(0,.01,(120,len(NAMES)+1)).cumsum(axis=0)),index=days,columns=NAMES+["SPY"])
        a=exposure(prices,days[-4])
        prices.iloc[-3:]*=99
        pd.testing.assert_frame_equal(a,exposure(prices,days[-4]))
        self.assertTrue(np.allclose(a.iloc[:,1:].mean(),0))
    def test_features(self):
        x=pd.DataFrame(np.arange(80).reshape(10,8),columns=EIGHT)
        g=design(x)
        self.assertEqual(g["quadratic8"].shape,(10,44))
        self.assertTrue(np.allclose(g["quadratic8"][:,8:].mean(axis=0),0))

@skipUnless(OUT.exists(),"需要首批本地风险输出")
class RiskAudit(TestCase):
    def test_decomposition(self):
        m=read(OUT/"manifest.json")
        for path,h in m["outputs"].items():
            self.assertEqual(digest((OUT/path).read_bytes()),h)
        x=pd.read_csv(OUT/"exposure.csv",index_col=0)
        stocks=pd.read_csv(OUT/"contribution.csv")
        for item in pd.read_csv(OUT/"risk.csv").itertuples():
            g=stocks[(stocks.history==item.history)&(stocks.model==item.model)].set_index("t")
            w=g.weight.reindex(x.index,fill_value=0)
            f=pd.read_csv(OUT/f"factor_cov_{item.history}.csv",index_col=0)
            d=pd.read_csv(OUT/f"specific_{item.history}.csv",index_col=0).variance
            c=pd.read_csv(OUT/f"daily_cov_{item.history}.csv",index_col=0)
            np.testing.assert_allclose(x@f@x.T+np.diag(d),c,atol=1e-12)
            self.assertAlmostEqual(w@c@w,item.daily**2)
            self.assertAlmostEqual(g.totalRiskShare.sum(),1)
            self.assertAlmostEqual(item.pool+item.industry+item.style+item.specific,1)
            self.assertAlmostEqual(g.ownShare.sum(),item.specific)
    def test_rank_and_risk_timing(self):
        a=pd.read_csv(OUT/"rank_holdings.csv")
        self.assertTrue((a.through<=a.signal).all())
        self.assertTrue((a.trade.isna()|(a.signal<a.trade)).all())
        self.assertTrue(np.allclose(a.groupby(["signal","model"]).weight.sum(),1))
        self.assertTrue(a.loc[a.signal=="2026-12-18","trade"].isna().all())
        b=pd.read_csv(OUT/"evaluation.csv")
        self.assertTrue(((b.signal<b.buy)&(b.buy<b.exit)).all())
        self.assertTrue(np.allclose(b.error,(b.realizedDaily-b.daily).abs()))
        self.assertTrue(np.allclose(b.directError,(b.realizedDaily-b.directDaily).abs()))
