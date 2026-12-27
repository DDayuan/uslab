"""Read a checked research snapshot without training, inference or recommendations."""
import argparse,json
import pandas as pd
from .run import HERE
from .data import sha

def number(x,scale=1,fmt=',.2f'):
    return '缺失' if pd.isna(x) else format(x/scale,fmt)

def describe(x,multiples,archive):
    lines=[f"{x.t} · {x.industry} · 历史快照 {x.signal}，非实时报价",
           f"报告期末 {x.end}，申报 {x.filed}，{x.url}",
           "过去十二个月（十亿美元）"]
    for k,label in [('sales','营收'),('operating','营业利润'),('net','净利润'),('cfo','经营现金流'),('fcf','自由现金流')]:
        lines.append(f"  {label}  {number(x[k],1e9)}")
    lines.extend([f"经营现金流 / 资产 {number(x.quality,fmt='.2%')}，披露期收入同比 {number(x.growth,fmt='.2%')}",
                  "估值倍数（稀释加权股数近似市值，仅作对照）"])
    for a in multiples.itertuples():
        peers=(f"{number(a.peer_multiple)}（{a.peer_count} 家）" if a.peer_count else '无可比同行')
        lines.append(f"  {a.basis}  {number(a.multiple)}，此前 {a.own_count} 个月中位数 {number(a.own_multiple)}，同行中位数 {peers}")
    lines.append("非正分母或缺字段时不计算倍数。各指标独立，没有合成价格。")
    if archive:
        g=archive['guide']
        c=archive['cons']
        lines.extend(["以下为单独归档的过期证据，不参与回测",
                      f"  公司指引 {g['published']} · {g['period']} · {g['guide']}",g['url'],
                      f"  {archive['guidanceCheck']} · {archive['bridge']}",
                      f"  机构快照 {c['date']} · FY{c['year']} 营收 {number(c['sales'])} 十亿美元，EPS {number(c['eps'])} 美元",
                      c['url']])
    else:lines.append('无相应公司指引及机构预期归档')
    return '\n'.join(lines)

def latest():
    dirs=sorted((HERE/'ab_results/B').glob('*/complete.json'))
    if not dirs:raise FileNotFoundError('run python -m alpha.ab B')
    folder=dirs[-1].parent
    manifest=json.loads(dirs[-1].read_bytes())
    for key in ('snapshot.csv','relative_values.csv','archived_forward.json'):
        if sha(folder/key)!=manifest[key]:raise ValueError('modified snapshot '+key)
    data=pd.read_csv(folder/'snapshot.csv')
    multiples=pd.read_csv(folder/'relative_values.csv')
    archive=json.loads((folder/'archived_forward.json').read_bytes())
    return data.set_index('t',drop=False),multiples,{r['t']:r for r in archive['rows']}

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('tickers',nargs='+',type=str.upper)
    args=parser.parse_args()
    data,values,archive=latest()
    for t in args.tickers:
        if t not in data.index:parser.error(f'{t} 不在本批股票池')
        print(describe(data.loc[t],values[values.t==t],archive.get(t))+'\n')
