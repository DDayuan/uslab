"""R1: independent research protocol. No forecast, broker, or external requests."""
from pathlib import Path
import argparse,csv,json
import numpy as np
import pandas as pd
from audit import prices,require,dates
from feeds import read,digest,save
from tech.market import UNIVERSE,CACHE,verify
from sessions import calendar,month_ends,next_session,review_dates,completed
from cashroa.filings import filings,panel

HERE=Path(__file__).resolve().parent
GOAL=.20
CUT="2024-12-31"
START="2022-03-07"
NAMES=sorted(UNIVERSE)
TICKERS=NAMES+["SPY"]

def portfolio(rows,n):
    if n=="SPY":return {"SPY":1.}
    cutoff=rows[n-1]["ratio"]
    free=sum(x["ratio"]>cutoff for x in rows)
    ties=sum(x["ratio"]==cutoff for x in rows)
    return {x["t"]:(1/n if x["ratio"]>cutoff else (n-free)/n/ties)
            for x in rows if x["ratio"]>=cutoff}

def schedule(px,history):
    ix=px.index
    signals={}
    book=[]
    for i in month_ends(ix):
        if i+1==len(ix):continue
        day=str(ix[i].date())
        require(next_session(day)==str(ix[i+1].date()),"缺少执行日")
        ranked=panel(history,day)
        signals[ix[i+1]]=ranked
        book.extend(dict(signal=day,trade=str(ix[i+1].date()),position=j+1,**x) for j,x in enumerate(ranked))
    return signals,book

def paths(px,signals,n):
    # On each execution close the old holdings earn that day's return. New
    # shares first participate on the next close. No final liquidation.
    trades=[d for d in signals if d in px.index]
    assert trades
    legs=[]
    for i,d in enumerate(trades):
        data=px.loc[d:(trades[i+1] if i+1<len(trades) else px.index[-1])]
        weights=portfolio(signals[d],n)
        w=np.array([weights.get(t,0.) for t in px.columns])
        assert abs(sum(w)-1)<1e-10
        ratios=data.values/data.values[0]
        legs.append((data.index,w,ratios@w,ratios[-1]*w))
    return legs

def run(legs,exposure=1.,cost=0.):
    peak=1.
    nav=1.
    dollars=np.zeros_like(legs[0][1])
    points=[1.]
    dates=[legs[0][0][0]]
    trades=[]
    for ix,w,gross,end in legs:
        # Cash reserve ratchets against every closing high observed so far.
        reserve=(1-GOAL)*peak if exposure=="floor" else 0.
        desired=lambda after:max(0.,after-reserve) if exposure=="floor" else exposure*after
        after=nav
        for _ in range(20):
            turn=np.abs(desired(after)*w-dollars).sum()
            value=nav-cost*turn
            if abs(after-value)<1.e-14:break
            after=value
        risky=desired(after)
        cash=after-risky
        trades.append(dict(date=str(ix[0].date()),stock=float(risky/nav),turnover=float(turn/nav)))
        curve=cash+risky*gross
        points[-1]=float(curve[0])
        points.extend(curve[1:])
        dates.extend(ix[1:])
        peak=max(peak,float(curve.max()))
        nav=float(curve[-1])
        dollars=end*risky
    series=pd.Series(points,index=pd.DatetimeIndex(dates))
    assert series.index.is_unique and series.min()>0
    return series,trades

def stats(nav):
    draw=1-nav/nav.cummax().clip(lower=1.)
    low=draw.idxmax()
    high=nav.loc[:low].idxmax()
    annual=float(nav.iloc[-1]**(365.2425/(nav.index[-1]-nav.index[0]).days)-1)
    return dict(start=str(nav.index[0].date()),end=str(nav.index[-1].date()),gain=float(nav.iloc[-1]-1),
                cagr=annual,dd=float(draw.max()),peak=str(high.date()),low=str(low.date()),
                breaches=int((draw>GOAL+1.e-10).sum()))

def calibrate(legs):
    # First drawdown crossing in the training segment. Confirm monotonicity
    # over the range as a numerical diagnostic, never pick a peak return.
    def loss(x):
        return stats(run(legs,x)[0])["dd"]
    grid=[loss(x) for x in np.linspace(0,1,101)]
    if min(np.diff(grid)) < -1e-8:raise ValueError("回撤非单调，不能二分")
    if grid[-1]<=GOAL:return 1.
    lo,hi=0.,1.
    for _ in range(44):
        mid=(lo+hi)/2
        if loss(mid)<=GOAL:lo=mid
        else:hi=mid
    return lo

def measure(px,signals,weight):
    metrics={}
    curves={}
    ledgers={}
    for n,label in ((4,"top4"),(5,"top5"),(6,"top6"),(25,"pool"),("SPY","spy")):
        legs=paths(px,signals,n)
        for exp,suffix in ([(1.,"")] if n in [4,6] else [(1.,""),("floor","_floor"),(weight,"_fit")]):
            k=label+suffix
            nav,ledger=run(legs,exp)
            curves[k]=nav
            metrics[k]=stats(nav)
            metrics[k].update(turnover=sum(x["turnover"] for x in ledger),oneBp=float(run(legs,exp,.0001)[0].iloc[-1]-1))
            ledgers[k]=ledger
    return metrics,pd.DataFrame(curves),ledgers

def windows(curves,signals):
    dates=[d for d in signals if d in curves.index]
    out=[]
    for i in range(len(dates)-12):
        a,b,c=dates[i],dates[i+1],dates[i+12]
        assert c.month==a.month and c.year==a.year+1
        row=dict(start=str(a.date()),end=str(c.date()))
        for label in ("top5","spy","pool"):
            row[label]=float(curves.at[c,label]/curves.at[a,label]-1)
        row["wait"]=float(curves.at[c,"top5"]/curves.at[b,"top5"]-1)
        row["dd"]=stats(curves.loc[a:c,"top5"]/curves.at[a,"top5"])["dd"]
        out.append(row)
    return out

def research(folder):
    raw=verify(folder)
    day=raw["session"]
    ix=calendar().sessions_in_range(START,day)
    px=pd.DataFrame({t:prices(folder,t,ix)[0] for t in TICKERS})
    require(px.index.equals(ix) and px.notna().all().all(),"价格缺失")
    history={t:filings(folder,t,day) for t in NAMES}
    signals,book=schedule(px,history)
    current=panel(history,day)
    train=px.loc[:CUT]
    hold=px.loc[px.index>pd.Timestamp(CUT)]
    weight=calibrate(paths(train,signals,5))
    metrics={}
    for section,data in [("train",train),("holdout",hold),("whole",px)]:
        metrics[section],curves,ledgers=measure(data,signals,weight)
    periods=windows(curves,signals)
    review=review_dates(day,1)[0]
    for r in current:
        q=read(folder/(r["t"]+".yahoo.json"))["chart"]["result"][0]
        pos=dates(q["timestamp"],"America/New_York").get_loc(pd.Timestamp(day))
        r["close"]=round(float(q["indicators"]["quote"][0]["close"][pos]),2)
        r["name"]=UNIVERSE[r["t"]][0]
    # Simulate a fresh investor for each rolling period, including a fresh HWM.
    legs=paths(px,signals,5)
    for i,row in enumerate(periods):
        nav,_=run(legs[i:i+12],"floor")
        row["floorGain"]=float(nav.iloc[-1]-1)
        row["floorDD"]=stats(nav)["dd"]
    series=curves[["top5","pool","spy","top5_floor","pool_floor","spy_floor"]]
    years=[]
    for y in sorted(set(series.index.year)):
        segment=series.loc[series.index.year==y]
        start=series.iloc[max(0,series.index.get_loc(segment.index[0])-1)]
        years.append({"year":int(y),**(segment.iloc[-1]/start-1).to_dict()})
    snapshot=[dict(day=str(d.date()),names=[r["t"] for r in ranked if r["t"] in portfolio(ranked,5)]) for d,ranked in signals.items()]
    report=dict(version="R1",id=folder.name,day=day,calibration=weight,goal=GOAL,
                expires=calendar().session_close(next_session(day)).isoformat(),
                yearly=years,ledger=snapshot,curveNames=list(series.columns),
                curve=[[str(day0.date()),*[round(float(v),7) for v in vals]] for day0,vals in zip(series.index,series.values)],
                review=review,execution=next_session(review),months=len(signals),rows=current,
                metrics=metrics,windows=periods,turns=ledgers["top5_floor"],holdings=portfolio(current,5),
                sources={k:{"sha256":v["sha256"],"received":v["received"],"url":v["url"]} for k,v in raw["files"].items()},
                sourceCode=digest(b"".join(p.read_bytes().replace(b"\r\n",b"\n") for p in sorted(HERE.glob("*.py"))+[HERE/"PROTOCOL.md",HERE/"template.html"])))
    return report,book,curves

def write_csv(path,records):
    keys=list(dict.fromkeys(k for r in records for k in r))
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=keys)
        writer.writeheader()
        writer.writerows(records)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--batch")
    args=p.parse_args()
    folder=CACHE/(args.batch or read(CACHE/"current.json")["id"])
    if folder.resolve().parent!=CACHE.resolve():raise ValueError("批次路径错误")
    report,book,curves=research(folder)
    if not args.batch and report["day"]!=completed():raise ValueError("需新行情")
    out=HERE/"output"/report["id"]
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/"filings.csv",book)
    write_csv(out/"universe.csv",report["rows"])
    write_csv(out/"rolling.csv",report["windows"])
    curves.to_csv(out/"nav.csv",encoding="utf-8-sig",index_label="date")
    (out/"study.json").write_bytes(json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<",r"\u003c").encode("utf8"))
    print(report["day"],report["holdings"],report["calibration"])
    for key,table in report["metrics"].items():
        print(key,"CAGR, cumulative, dd")
        for k,v in table.items():print(k,*[round(v[x]*100,2) for x in ["cagr","gain","dd"]])
    if (HERE/"template.html").exists():
        text=json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(",",":")).replace("<",r"\u003c")
        page=(HERE/"template.html").read_text(encoding="utf8").replace("__STUDY__",text)
        (out/"index.html").write_bytes(page.encode("utf8"))

if __name__=="__main__":main()
