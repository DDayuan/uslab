import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import numpy as np
import pandas as pd
from . import family_run as runner


class FreezeTests(TestCase):
    def test_expiry_and_no_overlap(self):
        ix=pd.bdate_range('2022-03-07','2025-06-30')
        days=runner.signals(ix,'discovery')
        self.assertEqual(ix[days[0]].year,2024)
        self.assertEqual(days[-1]+25,len(ix)-1)
        with self.assertRaises(ValueError):
            runner.signals(ix,'internal')
        with self.assertRaises(ValueError):
            runner.signals(ix.append(pd.DatetimeIndex(['2025-07-01'])),'discovery')

    def scores(self):
        rows=[]
        for model,score in [(runner.PRICE,1.),(runner.B,.5),(runner.C,2.)]:
            for i in range(42,47):
                rows.append(dict(model=model,seed=i,control=False,delay=2,
                                 rank_ic=score/10,net_ir=score,dd=.1,tail_loss_rate_15pct=.05))
        return pd.DataFrame(rows)

    def test_two_parents_and_tail_veto(self):
        f=self.scores()
        review=runner.review(f,[runner.B,runner.C])
        self.assertFalse(review['promoted'])
        self.assertEqual(review['passed'],[runner.C])
        c=f.model==runner.C
        for key,value in [('net_ir',.75),('rank_ic',.1),('dd',.11),('tail_loss_rate_15pct',.06)]:
            bad=f.copy()
            bad.loc[c,key]=value
            self.assertEqual(runner.review(bad,[runner.C])['passed'],[])
        f.loc[c&(f.seed==42),'rank_ic']=np.nan
        self.assertEqual(runner.review(f,[runner.C])['passed'],[])

    def test_paired_not_independent_medians(self):
        f=self.scores()
        f.loc[f.model==runner.B,'net_ir']=[.2,.3,.4,.5,.6]
        f.loc[f.model==runner.PRICE,'net_ir']=[.1,.2,.7,.8,.45]
        f.loc[f.model==runner.B,'rank_ic']=.3
        self.assertEqual(runner.review(f,[runner.B])['passed'],[runner.B])

    def test_refuse_reaudit_and_file_tampering(self):
        with tempfile.TemporaryDirectory() as path:
            batch=Path(path)
            lock={'tag':'demo'}
            stage=runner.reserve(batch,'internal',lock)
            (stage/'file.csv').write_text('before')
            runner.seal(stage)
            runner.verify(stage)
            with self.assertRaises(FileExistsError):
                runner.reserve(batch,'internal',lock)
            (stage/'file.csv').write_text('after')
            with self.assertRaises(ValueError):
                runner.verify(stage)

    def test_no_2026_if_all_failed(self):
        with tempfile.TemporaryDirectory() as path, patch.object(runner,'evaluate_stage') as test:
            decision=runner.finalize(Path(path),[],None)
            self.assertFalse(decision['promoted'])
            self.assertEqual(decision['status'],'sealed_unopened')
            test.assert_not_called()

    def test_final_cannot_add_failed_candidate_even_when_other_passed(self):
        with tempfile.TemporaryDirectory() as path,patch.object(runner,'load_panel') as load:
            batch=Path(path)
            lock=dict(config=runner.configuration())
            digests={}
            for name in ['discovery','proposal','internal']:
                folder=runner.reserve(batch,name,dict(lock,discovery=digests.get('discovery'),prior=dict(digests)))
                runner.write(folder/'result.json',dict(proposal=dict(accepted=False),passed=[runner.B]))
                runner.seal(folder)
                digests[name]=runner.verify(folder)
            with self.assertRaisesRegex(ValueError,'model roster'):
                runner.evaluate_stage(batch,'final',runner.CORE,dict(accepted=False),[runner.B])
            load.assert_not_called()
            self.assertFalse((batch/'final').exists())
