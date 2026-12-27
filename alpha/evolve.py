"""Native FactorRDLoop. Qwen chooses the parent and generates formula text via llama.cpp GBNF."""
import asyncio,json,os,subprocess,urllib.request
from pathlib import Path
from events.rdloop import (ROOT,Component,Hypothesis,FactorExperiment,FactorTask,HypothesisFeedback,
                           FactorRDLoop,BasePropSetting)
from .agent import ask,OUT
from .memory import check_idea,history as summarize_history,FIELDS
from .signals import GROUPS
from .operator_lab import trial as test_operator,revise

SOURCE=Path(os.environ['ALPHA_SOURCE'])
TRIALS=int(os.environ['ALPHA_TRIALS'])
REGISTRY=json.loads((SOURCE/'registry.json').read_bytes())
CANDIDATES={r['id']:r for r in REGISTRY if r.get('engine')=='paper_dsl_v1'}
GRAMMAR=r'''
root ::= (parent op signal | "correlation(" parent "," signal "," days ")" | "rank(" parent op signal ")")
parent ::= "rank(parent)" | "ts_rank(parent," days ")" | "decay_linear(rank(parent)," days ")"
signal ::= term | "(" term op term ")" | "rank(" term op term ")" | "ts_rank(" term "," days ")"
term ::= "rank(" field ")" | "sign(" field ")" | "rank(" rolling "(" field "," days "))" | "ts_rank(" field "," days ")" | "rank(correlation(" field "," field "," days "))"
rolling ::= "mean" | "stddev" | "decay_linear" | "delta" | "ts_min" | "ts_max"
op ::= "*" | "-" | "+"
days ::= "5" | "10" | "20" | "60" | "120"
'''.strip()
GRAMMAR+='\nfield ::= '+' | '.join(json.dumps(k) for k in sorted(FIELDS-{'parent'}))
OPERATOR=r'''
root ::= "def operator(x, y, z):\n    return " expr
expr ::= part op part | "(" part op part ")" op part | "abs(" part op part ")" op part
part ::= atom | "(" atom op atom ")" | "abs(" atom op atom ")"
atom ::= "x" | "y" | "z" | "abs(x)" | "abs(y)" | "abs(z)"
op ::= " + " | " - " | " * " | " / "
'''.strip()
FOCUS=os.environ.get('ALPHA_FOCUS')=='1'

def generate(folder,prompt,grammar=GRAMMAR,tag='generation'):
    req=dict(model='qwen3-local',messages=[dict(role='user',content=prompt+' /no_think')],grammar=grammar,
        temperature=0,seed=42,max_tokens=180,chat_template_kwargs={'enable_thinking':False})
    url='http://127.0.0.1:18089/v1/chat/completions'
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with client.open(urllib.request.Request(url,json.dumps(req).encode(),{'Content-Type':'application/json'}),timeout=180) as r:
        response=json.load(r)
    (folder/(tag+'.json')).write_text(json.dumps(dict(request=req,response=response),indent=2),encoding='utf8')
    choice=response['choices'][0]
    if choice['finish_reason']!='stop':raise ValueError('truncated formula')
    return choice['message']['content'].strip()

def correct_once(folder,source,reason):
    prompt=('Your last Python operator failed the synthetic test: '+reason+'. Original source: '+source+
        '. Write a different interaction. Use x (trend acceleration), y (closing pressure), z (relative volume). '
        'Each input must affect output. It must remain finite even when all three inputs are zero. '
        'Avoid division. Do not include explanations or constants.')
    updated=generate(folder,prompt,OPERATOR,'correction_request')
    (folder/'correction.py.txt').write_text(updated,encoding='utf8')
    check=revise(source,updated)
    (folder/'correction_review.json').write_text(json.dumps(check,indent=2),encoding='utf8')
    return check

class Scenario:
    def __init__(self):
        self.name='Generate a new contextual 20-session US technology alpha expression'

class Generator(Component):
    def gen(self,trace,plan):
        history=json.loads((OUT/'history.json').read_bytes())
        history+=summarize_history([dict(idea=e.idea,result=e.result) for e,_ in trace.hist])
        names=[k for k in CANDIDATES if k not in {z['parent'] for z in history}]
        if FOCUS:names=[k for k in names if k in GROUPS]
        if not names:raise ValueError('all parents attempted, manual review required')
        n=len(trace.hist)+1
        folder=OUT/f'trial{n}'
        folder.mkdir()
        context='Do not repeat these formulas or explanations. Past validation only: '+json.dumps(history[-2:],ensure_ascii=False)
        track=('reversal','continuation')[n-1] if FOCUS else None
        if track:
            context+=' Study '+track+' only. In this cohort the trailing 20-session return before the signal is '+(
                'negative. Look for recovery after temporary selling.' if track=='reversal' else
                'positive. Look for persistent upside rather than exhaustion.')
        desc={k:CANDIDATES[k]['review']['mechanism'] for k in names}
        pick=ask(f'select{n}','Pick one parent to investigate for 20-day returns. '+json.dumps(desc,ensure_ascii=False)+context,
                 dict(parent=dict(type='string',enum=names),mechanism=dict(type='string')))
        if pick['parent'] not in names:raise ValueError('unknown parent')
        r=CANDIDATES[pick['parent']]
        prompt=('Write one new alpha formula for 20-session relative returns. Higher scores should predict stronger returns. '
                'parent is the original signal '+r['formula']+'. Hypothesis: '+json.dumps(pick,ensure_ascii=False)+
                '. Use rank (cross-section) or ts_rank (history); context includes returns (close-to-close), '
                'intraday (open-to-close), pressure (close location), gap (overnight), range_pct (range/previous close), '
                'volume_change (log difference), gap_shock (log gap / preceding volatility), gap_repair (gap closure), '
                'relative_volume, relative_return (versus peers), reclaim (low breached then recaptured), breakout, '
                'prior_speed, recent_speed, acceleration, efficiency, downside, drawdown, distance_low, upper_wick, '
                'lower_wick, volume_pressure, accumulation, quality, growth, earningsyield, fcfyield, marginchange. '
                'Use at least one new context from the last two lists. Only output the expression. '+context)
        formula=generate(folder,prompt)
        pick.update(ask(f'explain{n}','Explain why this exact expression might predict stronger 20-session returns. '
                        'Name one failure condition. Do not copy the description. Parent: '+r['formula']+
                        '. Expression: '+formula+context,dict(hypothesis=dict(type='string'),risk=dict(type='string'))))
        idea=dict(**pick,formula=formula,track=track)
        idea['audit']=check_idea(idea,history,[z['review']['mechanism'] for z in CANDIDATES.values()])
        (folder/'idea.json').write_text(json.dumps(idea,indent=2),encoding='utf8')
        h=Hypothesis(pick['parent'],pick['hypothesis'],'context',r['formula'],pick['risk'],'local')
        h.idea=idea
        h.trial=folder.name
        return h

class Convert(Component):
    def convert(self,hypothesis,trace):
        i=hypothesis.idea
        exp=FactorExperiment(sub_tasks=[FactorTask(hypothesis.trial,i['hypothesis'],i['formula'])],hypothesis=hypothesis)
        exp.idea=i
        exp.trial=hypothesis.trial
        return exp

class Coder(Component):
    def develop(self,exp):
        from .language import parse
        exp.tree=parse(exp.idea['formula'],FIELDS)
        if not exp.idea['audit']:
            folder=OUT/exp.trial
            ask('challenge_'+exp.trial,'Independent pre-test review. Give three distinct failure modes, '
                'one sentence per field. No estimates or trading advice. Parent equation: '+
                CANDIDATES[exp.idea['parent']]['formula']+'; proposed formula: '+exp.idea['formula']+
                '; evaluation cohort: '+str(exp.idea['track']),
                {k:dict(type='string') for k in ('timing','selection_bias','economic_failure')})
            source=generate(folder,'Write one Python function representing a distinct interaction operator. '
                'x = standardized change of trend speed, y = closing pressure, z = relative volume. '
                'Use all three. Prefer finite behavior at zero, avoid ratios. No text. Research question: '+
                exp.idea['mechanism'],OPERATOR,'operator_request')
            (folder/'proposal.py.txt').write_text(source,encoding='utf8')
            review=test_operator(source)
            seen={p.read_text(encoding='utf8').strip() for p in OUT.glob('trial*/proposal.py.txt')
                  if p.parent!=folder}
            if source in seen:review.update(status='rejected',reason='duplicate within run')
            review['inputs']=['acceleration','pressure','relative_volume']
            (folder/'operator_review.json').write_text(json.dumps(review,indent=2),encoding='utf8')
            if review['status']=='rejected' and source not in seen:
                correct_once(folder,source,review.get('reason','invalid'))
        return exp

class Runner(Component):
    def develop(self,exp):
        if exp.idea['audit']:
            exp.result=dict(status='rejected before training',promoted=False,reason=exp.idea['audit'])
            (OUT/exp.trial/'result.json').write_text(json.dumps(exp.result),encoding='utf8')
            return exp
        subprocess.run([str(ROOT/'.venv/Scripts/python.exe'),'-X','utf8','-m','alpha.mining',exp.trial],
                       cwd=ROOT,check=True,timeout=240)
        exp.result=json.loads((OUT/exp.trial/'result.json').read_bytes())
        return exp

class Feedback(Component):
    def generate_feedback(self,exp,trace):
        return HypothesisFeedback(reason='Exploratory only. Compare net IR, IC and DD.',
            observations=json.dumps(exp.result),decision=False,acceptable=False)

async def main():
    names=dict(scen='Scenario',hypothesis_gen='Generator',hypothesis2experiment='Convert',
               coder='Coder',runner='Runner',summarizer='Feedback')
    loop=FactorRDLoop(BasePropSetting(**{k:'alpha.evolve.'+v for k,v in names.items()}))
    loop.plan={'features':{},'feature_codes':{}}
    await loop.run(loop_n=TRIALS)
    results=[dict(idea=e.idea,result=e.result) for e,_ in loop.trace.hist]
    if len(results)!=TRIALS:raise ValueError('incomplete trials')
    report=dict(model=os.environ['QWEN_GGUF'],weight_hash=os.environ['QWEN_SHA'],trials=results,promoted=False)
    (OUT/'result.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    (OUT/'registry.json').write_text(json.dumps(REGISTRY+[t['result'] for t in results if 'id' in t['result']],
                                     ensure_ascii=False,indent=2),encoding='utf8')

if __name__=='__main__':asyncio.run(main())
