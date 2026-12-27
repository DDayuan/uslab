"""Post hoc sensitivity diagnostics. The choice in experiment.json is never updated."""
import numpy as np
import pandas as pd
from risklab.sources import load, STORE, SYMBOLS
from .agent import prepare,score
from .research import OUT,KEY,CUT,data,evaluate

def main():
    x,tasks,k=data(True)
    d=x[x.trade>CUT].copy()
    _,_,old,_,_=load(STORE/"20261219T120508111705")
    sub=d[d.t.isin(SYMBOLS)].merge(old[KEY+["group"]].rename(columns={"group":"fine"}),on=KEY,validate="one_to_one")
    sample=sub[k].notna()&sub.capital.gt(0)&sub.group.notna()&sub.fine.notna()
    while True:
        prev=sample.copy()
        for by in ("group","fine"):
            sample &= sample.groupby([sub.signal,sub[by]]).transform("sum").gt(1)
        if prev.equals(sample):break
    wide=sub.copy()
    wide[k]=wide[k].where(sample)
    fine=wide.assign(group=wide.fine)
    oldgroups=sub.assign(group=sub.fine)
    # An admission-date filter removes pre-entry observations, not delisting bias.
    added=pd.read_csv(OUT/"coverage.csv").set_index("t").added
    x=x.copy()
    x.loc[~(x.signal>=x.t.map(added)),"capital"]=np.nan
    x[k]=score(prepare(x),tasks[k]["spec"])
    rows=[]
    for label,view in [("original_coarse",sub),("original_fine",oldgroups),
                       ("matched_coarse",wide),("matched_fine",fine),("wide_after_addition",x[x.trade>CUT])]:
        ic,obs,m=evaluate(view,{k:k})
        z=m[(m.metric=="rankIC")&(m.stage=="neutral")].copy()
        z["sample"]=label
        rows.append(z)
        if label=="matched_coarse":match=set(zip(obs.signal,obs.t))
        if label=="matched_fine" and match!=set(zip(obs.signal,obs.t)):raise ValueError("samples differ")
    table=pd.concat(rows)
    table.to_csv(OUT/"sensitivity.csv",index=False)
    print(table[["sample","h","n","avgNames","mean","hacT"]].round(5).to_string(index=False))
    print("Dropped from matched",sorted(set(sub.t)-{b for _,b in match}))

if __name__=="__main__":main()
