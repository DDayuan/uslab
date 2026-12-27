"""Native RD-Agent adapter for the locked A006 experiment, using local inference only."""
import asyncio
import json
import os
from pathlib import Path
import urllib.request
from events.rdloop import (Component,Hypothesis,FactorExperiment,FactorTask,HypothesisFeedback,
                           FactorRDLoop,BasePropSetting)
from .guard import proposal

OUT=Path(os.environ['ALPHA_REVIEW'])
FORMULA='-correlation(open, volume, 60)'

def ask(tag,prompt,schema):
    spec=dict(type='object',properties=schema,required=list(schema),additionalProperties=False)
    req=dict(model='qwen3-local',messages=[dict(role='user',content=prompt+' JSON only. /no_think')],
        temperature=0,seed=42,max_tokens=600,chat_template_kwargs={'enable_thinking':False},
        response_format=dict(type='json_schema',json_schema=dict(name=tag,strict=True,schema=spec)))
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url='http://127.0.0.1:18089/v1/chat/completions'
    with client.open(urllib.request.Request(url,json.dumps(req).encode(),{'Content-Type':'application/json'}),timeout=180) as r:
        answer=json.load(r)
    (OUT/(tag+'.json')).write_text(json.dumps(dict(request=req,response=answer),indent=2),encoding='utf8')
    choice=answer['choices'][0]
    if choice['finish_reason']!='stop':raise ValueError('incomplete')
    data=json.loads(choice['message']['content'])
    if set(data)!=set(schema):raise ValueError('unexpected field')
    return data

class Scenario:
    def __init__(self):
        self.name='A006 historical ablation, US technology, research only'

class Generator(Component):
    def gen(self,trace,plan):
        idea=proposal(ask('hypothesis',
            'Explain one possible mechanism for extending negative opening price vs share volume '
            'correlation from 10 to 60 sessions to forecast the next 20 sessions. No claims of results.',
            dict(parent=dict(type='string',enum=['A006']),window=dict(type='integer',enum=[60]),
                 mechanism=dict(type='string'))))
        h=Hypothesis('A006L',idea['mechanism'],'longer window','open and volume','test against base and original','historical')
        h.idea=idea
        return h

class Convert(Component):
    def convert(self,hypothesis,trace):
        exp=FactorExperiment(sub_tasks=[FactorTask('A006L',hypothesis.idea['mechanism'],FORMULA)],hypothesis=hypothesis)
        exp.idea=hypothesis.idea
        return exp

class Coder(Component):
    def develop(self,exp):
        proposal(exp.idea)
        exp.compiled='A006L'
        return exp

class Runner(Component):
    def develop(self,exp):
        if exp.compiled!='A006L':raise ValueError('unknown factor')
        exp.result=json.loads((OUT/'validation.json').read_bytes())
        return exp

class Feedback(Component):
    def generate_feedback(self,exp,trace):
        critique=ask('challenge',
            'Independently challenge a proposed 60-day negative open-volume correlation signal. '
            'Give three distinct possible weaknesses, one per field. No advice or invented facts. '
            'Historical tech validation only. dd is drawdown, lower is better. Higher net_ir and rank_ic preferred. '
            +json.dumps(exp.result),{k:dict(type='string') for k in ['sample_bias','timing','portfolio_risk']})
        if len({v.strip() for v in critique.values() if v.strip()})!=3:raise ValueError('incomplete critique')
        exp.critique=critique
        return HypothesisFeedback(reason='Only human review allowed',observations=json.dumps(critique),
                                  decision=False,acceptable=False)

async def main():
    names=dict(scen='Scenario',hypothesis_gen='Generator',hypothesis2experiment='Convert',
               coder='Coder',runner='Runner',summarizer='Feedback')
    loop=FactorRDLoop(BasePropSetting(**{k:'alpha.agent.'+v for k,v in names.items()}))
    loop.plan={'features':{},'feature_codes':{}}
    await loop.run(loop_n=1)
    if len(loop.trace.hist)!=1:raise ValueError('one trial required')
    exp,_=loop.trace.hist[0]
    result=dict(model=os.environ['QWEN_GGUF'],weight_hash=os.environ['QWEN_SHA'],idea=exp.idea,
                formula=FORMULA,validation=exp.result,unverified_critique=exp.critique,
                mode='locked validation replay',promoted=False)
    (OUT/'result.json').write_text(json.dumps(result,indent=2),encoding='utf8')

if __name__=='__main__':asyncio.run(main())
