import numpy as np
import pandas as pd

def plot(series,bars=False):
    a=np.array(series,float)
    low,high=min(0,a.min()),max(0,a.max())
    y=lambda v:25+145*(high-v)/(high-low or 1)
    colors=["#c54529","#dc8242","#a89439","#ac9e68","#85887e","#6e8588","#548ba0","#23739c","#308271","#006145"]
    out=['<svg viewBox="0 0 700 210" width="100%">']
    for v in set([low,0,high]):
        out.append(f'<path stroke="#ddd" d="M60 {y(v)}H680"/><text x="1" y="{y(v)+4}">{v:.2f}</text>')
    if bars:
        for j,v in enumerate(a[0]):
            out.append(f'<rect x="{65+j*62}" width="50" y="{min(y(0),y(v))}" height="{abs(y(v)-y(0))}" fill="{colors[j]}"/><text x="{75+j*62}" y="196">G{j+1}</text>')
    else:
        for j,r in enumerate(a):
            points=" ".join(f"{60+620*i/max(1,len(r)-1):.1f},{y(z):.2f}" for i,z in enumerate(r))
            out.append(f'<polyline stroke="{colors[j]}" stroke-width="1.7" fill="none" points="{points}"/>')
    return "".join(out)+"</svg>"

def render(data,out):
    html=['''<!doctype html><meta charset=utf-8><meta name="viewport" content="width=device-width"><title>因子验证</title>
<style>body{font:15px/1.7 system-ui;color:#173743;background:#f3f6f4;max-width:1060px;margin:auto;padding:18px}details{margin:12px 0;background:white;padding:14px;border-radius:10px}summary{cursor:pointer;font-weight:bold}table{width:100%;border-collapse:collapse;text-align:right;white-space:nowrap}td,th{padding:5px;border-bottom:1px solid #ddd}div{overflow:auto}svg{max-width:730px;display:block;font:12px system-ui}a{color:#006145}</style>
<h1>月度因子验证</h1>月末观察，下一交易日复权开盘模拟成交。中性化控制行业与稀释市值代理。ICIR 年化按 √(12 / 持有月数)，HAC t 考虑窗口重叠。日频门槛不能直接套用。<p>十组月度调仓，每组通常只有两三家公司。红色 G1 到绿色 G10。基准为同一有效池等权。曲线采用每日超额算术累加。净值按买卖各千一情景扣费，夏普使用零利率假设。只供诊断。</p>''']
    for r in data["groups"].itertuples():
        k=r.key
        s=data["summary"].query("key==@k and metric=='rankIC' and stage in ['raw','neutral','increment']").copy()
        s["stage"]=s.stage.map(dict(raw="原值",neutral="中性化",increment="剔除旧三项"))
        tab=s[["h","stage","n","mean","icir","annual","t","hacT","positive"]]
        tab.columns=["月","口径","期数","Rank IC","ICIR","年化 ICIR","近似 t","HAC t","正值比例"]
        html.append(f'<details><summary>{r.label}　G10 净年化超额 {r.annualExcess:.1%}　最大回撤 {r.dd:.1%}</summary><div>'+tab.round(3).to_html(index=False,border=0)+"</div>")
        a=data["monthly"].query("key==@k and stage=='neutral' and h==1")
        g=data["paths"].query("key==@k")
        cols=[f"G{i}" for i in range(1,11)]
        html.extend([f"<p>单调性 {r.mono:.2f}　净年化波动 {r.annualVol:.1%}　净夏普 {r.sharpe0:.2f}　IR {r.IR:.2f}　平均月买卖额 / 净值 {r.meanTraded:.1%}</p>",
            f"一个月累计 Rank IC　{a.signal.min()} 至 {a.signal.max()}",plot([a.cumRankIC]),
            "十组年化毛超额（%）",plot([[100*getattr(r,c) for c in cols]],True),
            f"十组累计毛超额（%）　{r.start} 至 {r.end}",plot(g[cols].values.T*100),
            "G10 累计毛超额（红）与 G10−G1 累计差（橙），单位 %",plot(g[["G10","spread"]].values.T*100),"</details>"])
    html.extend(f'<a href="{k}.csv">{k}.csv</a>　' for k in data)
    (out/"index.html").write_text("".join(html),encoding="utf8")
