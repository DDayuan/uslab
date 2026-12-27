"""Run the installed FactorRDLoop with constrained local components and no external LLM."""
import asyncio,json,os,subprocess
from pathlib import Path
import pandas as pd
from rdagent.app.qlib_rd_loop.factor import FactorRDLoop
from rdagent.components.workflow.conf import BasePropSetting
from rdagent.components.coder.factor_coder.factor import FactorExperiment,FactorTask
from rdagent.core.proposal import Hypothesis,HypothesisFeedback
from discovery.agent import OUT as DOUT,fingerprint

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"events"/"output"/DOUT.name
TASK="sec202_industry_reaction"
FORMULA="adj_return(before,ready) - mean(other_subindustry_returns(before,ready))"

class Scenario:
    def __init__(self):
        self.name="SEC events on US equities; exploration only"

class Component:
    def __init__(self,scenario=None):
        self.scenario=scenario

class Generator(Component):
    def gen(self,trace,plan):
        return Hypothesis("Positive relative reaction predicts one-month drift",
                          "Information may diffuse slowly","drift","8-K 2.02",
                          "Pre-registered test","No analyst snapshot backfill")

class Convert(Component):
    def convert(self,hypothesis,trace):
        t=FactorTask(TASK,hypothesis.hypothesis,FORMULA,variables={"group":"GICS Sub-Industry"})
        return FactorExperiment(sub_tasks=[t],hypothesis=hypothesis)

def execute(module,*args):
    subprocess.run([str(ROOT/".venv"/"Scripts"/"python.exe"),"-X","utf8","-m","events."+module,*args],
                   cwd=ROOT,check=True)

class Coder(Component):
    def develop(self,exp):
        task,=exp.sub_tasks
        if (task.factor_name,task.factor_formulation)!=(TASK,FORMULA):raise ValueError("unregistered expression")
        exp.implementation={"panel":fingerprint(ROOT/"events"/"panel.py"),
                            "study":fingerprint(ROOT/"events"/"study.py")}
        return exp

class Runner(Component):
    def develop(self,exp):
        execute("panel")
        execute("study","train")
        exp.result=pd.read_csv(OUT/"train_metrics.csv")
        return exp

class Feedback(Component):
    def generate_feedback(self,exp,trace):
        r=exp.result.query('pool=="all" and h==1').iloc[0]
        return HypothesisFeedback(reason="Exploration only. No automatic promotion.",
                   observations=f"months={int(r.n)}, RankIC={r['mean']:.6f}, HAC t={r.hacT:.4f}",
                   decision=False,acceptable=False)

async def main():
    names=dict(scen="Scenario",hypothesis_gen="Generator",hypothesis2experiment="Convert",
               coder="Coder",runner="Runner",summarizer="Feedback")
    settings=BasePropSetting(**{k:"events.rdloop."+v for k,v in names.items()})
    loop=FactorRDLoop(settings)
    loop.plan={"features":{},"feature_codes":{}}
    await loop.run(loop_n=1)
    (exp,feedback),=loop.trace.hist
    if getattr(feedback,"exception",None) is not None or exp is None or exp.result is None:
        raise RuntimeError(str(feedback))
    report=dict(engine="FactorRDLoop",backend="fixed-local",task=TASK,
                formula=FORMULA,implementation=exp.implementation,
                feedback=str(feedback),model=fingerprint(OUT/"model.json"))
    (OUT/"loop.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print("RD loop complete",report["feedback"])

if __name__=="__main__":asyncio.run(main())
