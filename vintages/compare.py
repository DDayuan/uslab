"""Compare archived estimates to the large retrospective mirror. Never splice the two."""
import sys,json
import pandas as pd
from .archive import D,HERE,OUT,ROOT,audit_file
from .download import table
from .build import verify
from tech.market import UNIVERSE
from discovery.agent import fingerprint
sys.path.insert(0,str(ROOT/"libs"))
import duckdb

KEY=["t","date","period","target","metric"]
VALUES=["consensus","count","low","high","year_ago"]

def extract(k):
    file=table(k)
    path=OUT/(k+"_mirror.csv")
    tickers=",".join("'"+t+"'" for t in sorted(UNIVERSE))
    with duckdb.connect() as con:
        data=con.execute(f"""select act_symbol as t,date,period,period_end_date as target,
                      consensus,count,low,high,year_ago from read_csv(?,all_varchar=true,header=true)
                      where act_symbol in ({tickers}) and period in ('Current Quarter','Next Quarter')
                      order by date,act_symbol,period""",[str(file)]).df()
    data["metric"]=k
    verify(not data.duplicated(KEY).any(),"duplicate "+k)
    data.to_csv(path,index=False)
    print(k,len(data),data.date.min(),data.date.max(),data.t.nunique(),data.date.nunique(),flush=True)
    return pd.read_csv(path)

def compare(d,h):
    dates=sorted(set(d.date)&set(h.date))
    m=d[d.date.isin(dates)][KEY+VALUES].merge(h[h.date.isin(dates)][KEY+VALUES],on=KEY,
                  how="outer",validate="one_to_one",indicator=True,suffixes=["","_mirror"])
    equal=pd.DataFrame({k:(m[k]==m[k+"_mirror"])|(m[k].isna()&m[k+"_mirror"].isna()) for k in VALUES})
    m["outcome"]=m._merge.astype(str)
    both=m._merge.eq("both")
    m.loc[both,"outcome"]="other_field_diff"
    m.loc[both&~equal.consensus,"outcome"]="estimate_diff"
    m.loc[both&equal.all(axis=1),"outcome"]="same"
    m.loc[both&m.consensus.isna()&m.consensus_mirror.isna(),"outcome"]="missing_both"
    return m

def main():
    broad=pd.concat([extract(k) for k in ("sales","eps")])
    d=pd.read_csv(OUT/"quarterly.csv")
    m=compare(d,broad)
    print("overlap dates",m.date.nunique(),m.outcome.value_counts().to_dict())
    m.to_csv(OUT/"reconciliation.csv",index=False)
    files=[*OUT.glob("*.csv"),OUT/"missing.json",*HERE.glob("*.py"),HERE/"issuer.json",*D.glob("*.receipt"),
           *D.parent.glob("*.csv.receipt")]
    (OUT/"manifest.json").write_text(json.dumps({p.relative_to(HERE.parent).as_posix():fingerprint(p) for p in files},indent=2))
if __name__=="__main__":main()
