"""Public API. Custom factors use signal, t, value. No labels accepted."""
from .run import (FACT, STORE, load, opens, panel, summary, portfolios, duplicates,
                  require, pd, np, COMPONENTS)

def build_metrics(factor_df=None,*,batch="20261219T120508111705"):
    require(batch.replace("T","").isdigit(),"批次名称异常")
    root=STORE/batch
    m,px,d,_,status=load(root)
    op=opens(root,px.index)
    names=dict(FACT)
    if factor_df is not None:
        require(set(factor_df.columns)=={"signal","t","value"},"因子需包含 signal,t,value")
        a=factor_df.rename(columns={"value":"candidate"}).copy()
        a["signal"]=pd.to_datetime(a.signal).dt.strftime("%Y-%m-%d")
        require(not a.duplicated(["signal","t"]).any() and np.isfinite(a.candidate.dropna()).all(),"重复或非有限值")
        require(len(a.merge(d[["signal","t"]],on=["signal","t"]))==len(a),"非样本月末或未知代码")
        d=d.merge(a,on=["signal","t"],how="left",validate="one_to_one")
        names["candidate"]="候选因子"
    ic,obs=panel(px,d,op,names)
    s=summary(ic,names)
    groups,nav,tx=portfolios(op,obs,.002/2,names)
    ic["cumRankIC"]=ic.groupby(["key","h","stage"]).rankIC.cumsum()
    dup=duplicates(obs,ic,nav,names)
    screen=[]
    for k in names:
        rows=dup[(dup.h==1)&((dup.key==k)|(dup.other==k))].dropna(subset=["ranks"])
        if k!="candidate":rows=rows[~((rows.key=="candidate")|(rows.other=="candidate"))]
        if rows.empty:continue
        best=rows.loc[rows.ranks.abs().idxmax()]
        screen.append(dict(key=k,nearest=best.other if best.key==k else best.key,correlation=best.ranks,
                           maxAbs=abs(best.ranks),belowHalf=abs(best.ranks)<.5))
    if factor_df is not None:require("candidate" in set(s.key),"候选因子可用截面不足")
    return dict(summary=s,monthly=ic,signals=obs,groups=groups,paths=nav,turnover=tx,
                duplicates=dup,screen=pd.DataFrame(screen)),m,status

def evaluate_factor(factor_df,**kwargs):
    return build_metrics(factor_df,**kwargs)[0]
