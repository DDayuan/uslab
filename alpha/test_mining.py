import unittest
import pandas as pd
import numpy as np
from .mining import compile_idea,transform,assess,context
from .test_library import fixture

class Mining(unittest.TestCase):
    def test_extended(self):
        from .memory import FIELDS
        from .signals import TECH,REPORTS
        self.assertEqual(FIELDS,TECH|{k.lower() for k in REPORTS}|{'parent'})
        for key in FIELDS-{'parent'}:
            compile_idea('rank(parent)*rank('+key+')')
        from .local import select_model
        self.assertEqual(select_model('8b').name,'Qwen3-8B-Q4_K_M.gguf')
        self.assertEqual(select_model('0.6b').name,'Qwen3-0.6B-Q8_0.gguf')
        with self.assertRaises(ValueError):select_model('other')

    def test_registry_history(self):
        from .memory import merge
        rec=dict(id='E01',parent='A001',formula='rank(parent)+rank(gap)',promoted=False)
        attempted=dict(idea=dict(parent='A001',formula=rec['formula'],hypothesis='original'),
                       result=rec)
        records=merge([dict(id='A001')],[attempted,attempted],['original'])
        self.assertEqual(len(records),2)
        self.assertEqual(records[1]['audit'],['copied mechanism'])
        self.assertFalse(records[1]['promoted'])

    def test_memory(self):
        from .memory import check_idea,history
        prior=[dict(parent="A001",formula="rank(parent)*rank(returns)",hypothesis="same")]
        idea=dict(parent="A002",formula="rank(parent)*rank(gap)",hypothesis="new")
        self.assertEqual(check_idea(idea,prior,["original"]),[])
        self.assertIn('copied mechanism',check_idea(idea,prior,['new']))
        for expr in ('rank(parent)*rank(returns)','rank(returns) * rank(parent)'):
            self.assertIn('repeated structure',check_idea(dict(idea,formula=expr),prior,[]))
        self.assertIn('repeated hypothesis',check_idea(dict(idea,hypothesis="same"),prior,[]))
        self.assertNotIn('sealed',str(history([dict(idea=idea,result=dict(sealed='hidden'))])))

    def test_guard(self):
        expr="rank(parent)*rank(mean(intraday,20))"
        self.assertEqual(compile_idea(expr)[0],'*')
        for bad in ['parent','rank(parent)','parent*0+gap','parent+future','parent+delay(gap,-3)',
                    'parent+open','parent+return_20','parent.__class__','import os','parent+mean(gap,500)',
                    'parent+gap/0','parent+parent+gap']:
            with self.subTest(bad=bad),self.assertRaises(ValueError):compile_idea(bad)

    def test_transform(self):
        p=fixture()
        x=p['close']
        expr='rank(parent)-ts_rank(intraday,5)'
        a=transform(expr,x,p)
        expected=x.rank(axis=1,pct=True)-(x/p['open']-1).rolling(5).rank(pct=True)
        np.testing.assert_allclose(a,expected,equal_nan=True)
        p['open'].iloc[-1]=11
        np.testing.assert_allclose(transform(expr,x,p).iloc[:-1],a.iloc[:-1],equal_nan=True)
        with self.assertRaises(ValueError):transform('parent+gap-gap',x,p)

    def test_review(self):
        b=dict(rank_ic=.02,net_ir=.1,dd=.25)
        a=dict(rank_ic=.03,net_ir=.2,dd=.24)
        self.assertFalse(assess(dict(base=b,original=b,evolved=b))['improved'])
        self.assertTrue(assess(dict(base=b,original=b,evolved=a))['improved'])
        self.assertFalse(assess(dict(base=b,original=b,evolved=a))['promoted'])

    def test_context(self):
        p=fixture()
        f=context(p)
        for key in ['returns','intraday','gap','range_pct','pressure','volume_change']:
            self.assertIn(key,f)
        self.assertTrue(f['gap'].iloc[0].isna().all())
