import unittest
from .guard import proposal, aggregate
from .run import decision
import pandas as pd

class Agent(unittest.TestCase):
    def test_constraint(self):
        idea=dict(parent='A006',window=60,mechanism='test reversal')
        self.assertEqual(proposal(idea)['window'],60)
        for change in [dict(parent='A007'),dict(window=40),dict(code='anything')]:
            with self.assertRaises(ValueError):proposal({**idea,**change})

    def test_sealed(self):
        rows=[dict(model=m,section='full',cost=.001,h=20,d=2,rank_ic=.01,net_ir=.2,dd=.3,periods=24,
                   secret='HIDDEN') for m in ['base','base_10','base_60']]
        result=aggregate(rows)
        self.assertNotIn('HIDDEN',str(result))
        self.assertEqual(result,aggregate(rows+[{**rows[0],'section':'sealed','rank_ic':1}]))
        with self.assertRaises(ValueError):aggregate(rows[:2])
        with self.assertRaises(ValueError):aggregate(rows+rows)
        self.assertFalse(decision(pd.DataFrame(rows))['improved'])
