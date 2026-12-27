"""Two offline RD-Agent trials. Only validated enums enter the evaluator."""
import json,asyncio,urllib.request,os
import pandas as pd
from events.rdloop import ROOT,Scenario,Component,Hypothesis,FactorExperiment,FactorTask,HypothesisFeedback,FactorRDLoop,BasePropSetting
from discovery.agent import fingerprint
DATA=ROOT/"vintages"/"daily"/"trials.csv"
B=ROOT/"vintages"/"pilot"/"observations.csv"
MODEL="qwen3-local"
ENDPOINT="http://127.0.0.1:18089/v1/chat/completions"
FIELDS={"change":"percentage EPS revision","recent":"previous month stock return","count":"analyst coverage","previous":"preceding revision for same quarter","countShift":"change in analyst count"}
CUT="2024-12-31"
OUT=ROOT/"vintages"/"local_trials"

def ask(history):
    allowed=[k for k in FIELDS if k not in [r["idea"]["field"] for r in history]]
    prompt="""You are a financial researcher. Propose one testable hypothesis about which technology stocks with positive quarterly EPS revisions outperform their peers over two months. Only use a within-month above-median or below-median condition on one feature. Missing values excluded, ties are in the control. Choose a new feature. Explain why and what could falsify the hypothesis. Respond with JSON only, no code. Fields: """+json.dumps({k:FIELDS[k] for k in allowed})+" Prior trials (exploration only): "+json.dumps(history,ensure_ascii=False)+" /no_think"
    schema={"type":"object","properties":{"field":{"type":"string","enum":allowed},"direction":{"type":"string","enum":["above","below"]},"reason":{"type":"string"},"risk":{"type":"string"}},"required":["field","direction","reason","risk"],"additionalProperties":False}
    req={"model":MODEL,"messages":[{"role":"user","content":prompt}],"temperature":0,"seed":42,"max_tokens":600,"chat_template_kwargs":{"enable_thinking":False},"response_format":{"type":"json_schema","json_schema":{"name":"hypothesis","strict":True,"schema":schema}}}
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with client.open(urllib.request.Request(ENDPOINT,json.dumps(req).encode(),{"Content-Type":"application/json"}),timeout=240) as r:
        answer=json.load(r)
    choice=answer["choices"][0]
    if choice["finish_reason"]!="stop":raise ValueError("incomplete answer")
    idea=json.loads(choice["message"]["content"])
    if set(idea)!=set(schema["required"]) or idea["field"] not in allowed or idea["direction"] not in ["above","below"]:raise ValueError("invalid response")
    (OUT/f"call{len(history)+1}.json").write_text(json.dumps(dict(request=req,response=answer),ensure_ascii=False,indent=2),encoding="utf8")
    return idea

def evaluate(idea,test=False):
    path=OUT/("later.csv" if test else "early.csv")
    b=pd.read_csv(path)
    if (test and not (b.trade>CUT).all()) or (not test and not (b.exit2<=CUT).all()):raise ValueError("time")
    rows=[]
    for dt,a in b.dropna(subset=[idea["field"]]).groupby("trade"):
        v=a[idea["field"]]
        sig=v>v.median() if idea["direction"]=="above" else v<v.median()
        if not sig.any() or sig.all():continue
        rows.append(dict(trade=dt,n=int(sig.sum()),baseN=int((~sig).sum()),ret=a.ret2[sig].mean(),base=a.ret2[~sig].mean(),mae=a.mae2[sig].mean(),baseMae=a.mae2[~sig].mean()))
    m=pd.DataFrame(rows)
    if m.empty:return {"months":0}
    m["spread"]=m.ret-m.base
    m.to_csv(OUT/(idea["field"]+("_later" if test else "_early")+".csv"),index=False)
    return dict(months=len(m),wins=int((m.spread>0).sum()),**{k:round(float(m[k].mean()),6) for k in ["ret","base","spread","mae","baseMae"]})

class Generator(Component):
    def gen(self,trace,plan):
        history=[dict(idea=e.idea,exploration=e.result) for e,_ in trace.hist]
        idea=ask(history)
        h=Hypothesis(idea["field"]+" "+idea["direction"]+" median",idea["reason"],idea["reason"],"positive EPS revision",idea["risk"],"local")
        h.idea=idea
        return h

class Convert(Component):
    def convert(self,hypothesis,trace):
        i=hypothesis.idea
        exp=FactorExperiment(sub_tasks=[FactorTask(i["field"],i["reason"],hypothesis.hypothesis)],hypothesis=hypothesis)
        exp.idea=i
        return exp

class Coder(Component):
    def develop(self,exp):
        if exp.idea["field"] not in FIELDS or exp.idea["direction"] not in ["above","below"]:raise ValueError("unsupported")
        return exp

class Runner(Component):
    def develop(self,exp):
        exp.result=evaluate(exp.idea)
        return exp

class Feedback(Component):
    def generate_feedback(self,exp,trace):
        return HypothesisFeedback(reason="Exploratory only",observations=json.dumps(exp.result),decision=False,acceptable=False)

async def main():
    OUT.mkdir(exist_ok=True)
    b=pd.read_csv(B)
    b=b[(b.change>0)&b.exit2.notna()].copy()
    b["countShift"]=b["count"]-b.priorCount
    b[b.exit2<=CUT].to_csv(OUT/"early.csv",index=False)
    cfg=dict(scen="Scenario",hypothesis_gen="Generator",hypothesis2experiment="Convert",coder="Coder",runner="Runner",summarizer="Feedback")
    loop=FactorRDLoop(BasePropSetting(**{k:"events.local_trials."+v for k,v in cfg.items()}))
    loop.plan={"features":{},"feature_codes":{}}
    await loop.run(loop_n=2)
    if len(loop.trace.hist)!=2 or not (OUT/"call2.json").exists():raise RuntimeError("two trials required")
    trials=[dict(idea=e.idea,early=e.result) for e,_ in loop.trace.hist]
    if len({x["idea"]["field"] for x in trials})!=2:raise ValueError("duplicate")
    (OUT/"locked.json").write_text(json.dumps(trials,indent=2),encoding="utf8")
    b[b.trade>CUT].to_csv(OUT/"later.csv",index=False)
    for r in trials:r["later"]=evaluate(r["idea"],True)
    report=dict(model=os.environ["QWEN_GGUF"],weightHash=os.environ["QWEN_SHA"],inputHash=fingerprint(B),locked=fingerprint(OUT/"locked.json"),trials=trials)
    (OUT/"result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps(trials,ensure_ascii=False))

if __name__=="__main__":asyncio.run(main())
