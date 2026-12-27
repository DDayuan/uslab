"""Read-only sensitivity check. No changes to the research server or published orders."""
import argparse
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from feeds import read
from research import factors
from tech.market import CACHE
from tech.strategy import TICKERS,market,walk,screen,simulate,MODES


def compact(w,score,count):
    # Preserve the total stock budget each month, reapply the 25% per-name limit.
    ids=sorted((i for i in range(len(w)) if w[i]>0),
               key=lambda i:(-round(w[i],10),-score[i],TICKERS[i]))[:count]
    new=np.zeros(len(w))
    left=w.sum()
    while ids:
        amounts=left*w[ids]/w[ids].sum()
        if max(amounts)<=.25+1e-10:
            new[ids]=amounts
            break
        i=ids.pop(int(np.argmax(amounts)))
        new[i]=.25
        left-=.25
    if abs(sum(new)-sum(w))>1e-7 or max(new)>.2500001:
        raise ValueError("无法在个股上限内保持原股票预算")
    return new


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch",nargs="?",default=read(CACHE/"current.json")["id"])
    args=parser.parse_args()
    folder=(CACHE/args.batch).resolve()
    if folder.parent!=CACHE.resolve():raise ValueError("批次错误")
    adj,fx,_,_,sec=market(folder)
    x,*_,weights=walk(adj,fx,sec)
    f=factors(adj)
    scores={k:screen(adj,f,sec,k)[0].score.fillna(-1).to_numpy() for k in weights}
    print(folder.name,adj.index[min(weights)].date(),adj.index[-1].date(),len(weights),"次月末复核")
    print("组合,同权重次序,月均持股数,美元账户年化,最大回撤,最差252日,年换手金额/净值")
    for n in (None,10,5,4):
        for sign in ((1,-1) if n else (1,)):
            orders={k:compact(v,sign*scores[k],n) for k,v in weights.items()} if n else weights
            _,s=simulate(adj,orders,MODES["reserve"])
            count=np.mean([np.count_nonzero(v) for v in orders.values()])
            label=("综合分高优先" if sign==1 else "综合分低优先") if n else "原样"
            print(f"{n or '原方案'},{label},{count:.2f},{s['cagr']:.3%},{s['dd']:.3%},{s['worst']:.3%},{s['turnover']:.3f}")
    chosen=compact(x.focus.to_numpy(),x.score.fillna(-1).to_numpy(),5)
    print("本期前五演示，权重相同优先综合分高者，按净值高点、18%初始上限，无额外金额预留")
    for t,weight in zip(TICKERS,chosen):
        if weight:print(t,f"{weight*.18:.3%}")
    print("仅检验集中度。保留每月原信号的股票预算，未重新优化行业权重，过往表现不能保证未来结果。")


if __name__=="__main__":main()
