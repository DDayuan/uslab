'use strict'
const $=id=>document.getElementById(id),fmt=(x,n=2)=>Number(x).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n}),usd=x=>(x<0?'−$':'$')+fmt(Math.abs(x)),pct=(x,n=1)=>x==null?'—':fmt(100*x,n)+'%',num=x=>x==null?'—':'<span class="'+(x>=0?'pos':'neg')+'">'+(x>0?'+':'')+pct(x)+'</span>'
const esc=s=>String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))
const link=(url,text)=>'<a href="'+esc(url)+'" target="_blank" rel="noreferrer">'+esc(text)+' ↗</a>'
const tag=(text,alert=false)=>'<span class="tag '+(alert?'amber':'')+'">'+text+'</span>'
const table=(headers,rows)=>'<div class="scroll"><table><thead><tr>'+headers.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr '+(row.t?'data-t="'+row.t+'"':'')+'>'+row.map(i=>'<td>'+i+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'
const cell=(k,v)=>'<div class="k"><small>'+k+'</small><b class="num">'+v+'</b></div>'
const palette=['#0b715e','#bf7e30','#7798bc','#975880','#7b9876']
const langs={TSLA:'tesla 特斯拉 马斯克',AAPL:'apple 苹果',AMZN:'amazon 亚马逊',CSCO:'cisco 思科',GOOGL:'google alphabet 谷歌',MSFT:'microsoft 微软',ANET:'arista 阿里斯塔',CRM:'salesforce 赛富时',ADBE:'adobe 奥多比',INTU:'intuit 财捷',NVDA:'nvidia 英伟达',AMD:'超威',META:'facebook 脸书',ORCL:'oracle 甲骨文',PANW:'paloalto 派拓',QCOM:'qualcomm 高通',AVGO:'broadcom 博通',INTC:'intel 英特尔',TXN:'德州仪器 德仪',MU:'美光 micron',KLAC:'科磊',LRCX:'泛林 拉姆',AMAT:'应用材料',NOW:'servicenow',IBM:'国际商业机器'}
const notes={ TSLA:['三季度营收同比下降约 0.17%，营业利润率 2.56%。过去 60 个月末有 54 个可比，PE 中位数 122.59 倍，当前约 398 倍。FSD v15 仍需监督。关注 Optimus 付费交付、故障率和单位成本，暂不计入未来利润。','https://www.sec.gov/Archives/edgar/data/1318605/000162828026066775/tsla-20260930.htm'],
 AAPL:['苹果最新一季营收同比约增 12%，服务收入创新高。波动相对低，但估值偏高，需验证服务增长与毛利率能否持续。','https://www.apple.com/newsroom/2026/11/apple-reports-fourth-quarter-results/'],
 AMZN:['AWS 收入同比增长 39%，但截至三季末的过去一年自由现金流为负 424 亿美元。留意 AI 基建投入何时转成现金回报。','https://ir.aboutamazon.com/news-release/news-release-details/2026/Amazon-com-Announces-Third-Quarter-Results/'],
 CSCO:['网络产品收入增长 43%，服务收入只增长 1%。与 ANET 同受网络建设周期影响，避免把两家公司视作独立风险。','https://newsroom.cisco.com/c/r/newsroom/en/us/a/y2026/m11/cisco-reports-first-quarter-earnings.html'],
 ANET:['三季度收入增长 58.5%，营业利润率 44.9%。高估值和高波动限制仓位，不能因增长快就给最大权重。','https://investors.arista.com/Communications/Press-Releases-and-Events/Press-Release-Detail/2026/Arista-Networks-Inc--Reports-Third-Quarter-2026-Financial-Results/'],
 MSFT:['微软云收入增长 30%。PE 约 22 倍，过去 60 个月末仅 1 次更低。盈利能力较强，但股价仍低于长期均线，先保留基础仓位。','https://www.microsoft.com/en-us/Investor/earnings/FY-2027-Q1/press-release-webcast'],
 GOOGL:['三季度营业利润增长约 30%。前九个月股权证券净收益约 1,273 亿美元，抬高滚动利润。过去 60 个月末有 53 个可比，市值 / 营业利润中位数约 22.17 倍，当前 20.88 倍。机器人收入尚未单独估入。','https://www.sec.gov/Archives/edgar/data/1652044/000165204426000084/goog-20260930.htm'],
 CRM:['订阅与支持收入增速改善，关注剔除 Informatica 并购后的内生增长，股价尚未重回长期均线。','https://investor.salesforce.com/news/news-details/2026/Salesforce-Delivers-Record-Third-Quarter-Fiscal-2027-Results/default.aspx'],
 ADBE:['12 月 9 日的业绩快报显示四季度收入增长 11%，全年摊薄 EPS 为 18.27 美元。下面模型仍按已归档 10-Q 计算，注意数据期差。','https://www.sec.gov/Archives/edgar/data/796343/000079634326000177/adbeex991q426.htm'],
 INTU:['Online Ecosystem 收入同比增长 20%。财税业务有季节性，单季度利润率不能简单年化。','https://investors.intuit.com/sec-filings/all-sec-filings/content/0000896878-26-000045/intu-20261031.htm'],
 META:['最新季度含约 98.9 亿美元法律相关费用，报告利润率显著下降。规则按披露口径处理，下一季再核对一次性项目。','https://investor.atmeta.com/investor-news/press-release-details/2026/Meta-Reports-Third-Quarter-2026-Results/'],
 NVDA:['当前 PE 13.28 倍，过去 60 个月末中有 49 个可比，PE、PS 和 PB 均低于这些观测值。季度营收同比增长约 103%，63 日波动率约 83%。原策略未入选。偏好组合另分配半份额外预算，需跟踪客户集中、管理层变动与调查进展。','https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-20261025.htm']
}
let r,s,plan,page='home',timer,tick,seq=0,detailTicker
const titles={home:'科技股组合',value:'估值与期权实验',all:'个股比较',test:'美元账户回撤检验',audit:'来源与校验'}
const warn=msg=>{$('alert').textContent=msg||'';$('alert').hidden=!msg}
function stockrow(t,row){row.t=t;return row}
const sym=t=>'<button>'+t+'</button><small>'+r.assets[t].name+'</small>'
function label(a){return a.basic&&a.tilt?'基础 + 趋势':a.basic?'基础仓':a.tilt?'趋势仓':a.sec?'观察':'财报缺项'}
function plot(obj,items,n=0){
 const ix=n?Math.max(0,obj.dates.length-n-1):0,d=obj.dates.slice(ix)
 const series=items.map(([key,name],i)=>({name,c:palette[i],p:obj[key].slice(ix).map(x=>x/obj[key][ix]-1)}))
 const v=series.flatMap(z=>z.p),lo=Math.min(...v),hi=Math.max(...v)
 const X=k=>14+k/(d.length-1)*630,Y=x=>15+(hi-x)/(hi-lo||1)*170
 let svg='<svg class="chart" viewBox="0 0 710 222" role="img" aria-label="美元累计收益">'
 for(let i=0;i<=4;i++){
  let a=lo+(hi-lo)*i/4,j=Math.round((d.length-1)*i/4)
  svg+='<path d="M14 '+Y(a)+'H644" stroke="#e3eae4"/><text x="651" y="'+(Y(a)+4)+'">'+pct(a,0)+'</text><text x="'+X(j)+'" y="211" text-anchor="'+(i===0?'start':i===4?'end':'middle')+'">'+d[j].slice(0,7)+'</text>'
 }
 for(const z of series)svg+='<polyline fill="none" stroke="'+z.c+'" stroke-width="2" points="'+z.p.map((a,i)=>X(i).toFixed(1)+','+Y(a).toFixed(2)).join(' ')+'"/>'
 return '<div class="legend">'+series.map(z=>'<span><i class="sw" style="background:'+z.c+'"></i>'+z.name+' '+pct(z.p.at(-1))+'</span>').join('')+'</div><div class="plot">'+svg+'</svg></div>'
}
function clearPlan(msg){
 plan=null;$('summary').innerHTML='<h2>暂停金额试算</h2><small>'+esc(msg)+'</small>'
 for(const id of ['orders','stress','caption','schedule','watch'])$(id).innerHTML=''
 if($('dialog').open)$('dialog').close()
}
function portfolio(){
 const p=plan,mode=p.mode,risk=mode==='stress',focus=p.style==='focus',m=r.stats[focus?(risk?'focusStress':'focusReserve'):mode],picks=Object.keys(p.lines).filter(t=>p.lines[t].target>0).sort((a,b)=>p.lines[b].target-p.lines[a].target)
 let groups=[['科技股 '+pct(p.target/p.nav),'#d3ed9a',p.target],['美元现金 '+pct(p.cash/p.nav),'#5e9785',p.cash]]
 $('summary').innerHTML='<div class="grid">'+cell('股票目标 · USD',usd(p.target))+cell(p.ready?'本批预算':'本批预演',usd(p.buy))+cell('完成后美元现金',usd(p.cash))+cell('模拟最大回撤',pct(m.dd,2))+'</div><div class="meter">'+groups.map(([name,c,v])=>'<span style="background:'+c+';width:'+100*v/p.nav+'%"></span>').join('')+'</div><div class="legend">'+groups.map(([name,c])=>'<span><i class="sw" style="background:'+c+'"></i>'+name+'</span>').join('')+'<small>账户 '+usd(p.nav)+'　·　目标回撤 20%　·　'+(risk?'60% 下跌压力试算':'严格风险预算')+'</small></div>'
 $('caption').innerHTML=picks.length+' 家 · '+(focus?'75% 按原策略分配。额外预留谷歌 15%、英伟达 10%，须营收增长 ≥ 10%、营业利润率 ≥ 20%、营业利润同比增长。波动超过 70% 时额外份额减半，超过 100% 取消，单股最多占股票预算 25%，未用部分留现金。':'70% 基础仓 + 30% 趋势仓。')+(p.notes.length?'<div class="warn">'+p.notes.map(esc).join(' ')+'</div>':'')
 const held=Object.keys(p.lines).filter(t=>p.lines[t].owned&&!picks.includes(t))
 $('orders').innerHTML=table(['公司','收盘价','占账户','目标金额',p.ready?'本批预算':'本批预演','估计整股'],[...picks,...held].map(t=>{
  const l=p.lines[t],a=r.assets[t]
  return stockrow(t,[sym(t),usd(a.close),pct(l.target/p.nav,2),'<b>'+usd(l.target)+'</b>',l.trim?'复核减仓 '+usd(l.trim):usd(l.buy),l.whole])
 }))
 $('schedule').innerHTML='<div class="split"><h2>建仓节奏</h2>'+tag('按美东交易日')+'</div><div class="steps">'+p.schedule.map((d,i)=>'<div class="date"><small>'+['首批','第二批','第三批'][i]+' · 累计 '+[50,75,100][i]+'%</small><b>'+d.trade+'</b><small>'+d.review+' 收盘后复核</small></div>').join('')+'</div><p>按到账当月月末开始复核，若错过本批窗口则顺延至下一次月末。后续每次复核必须用最新数据和持仓重算，只有仍符合规则才补差额。股票失去资格或持仓超标时先复核减仓。日期是观察窗口，不自动执行。</p><p class="note">新快照会重列时间表，非订单账本。首批后记录日期及成交金额。模拟收盘价不代表成交报价。仅有整股权限时减少数量，剩余资金保留美元。</p>'
 $('stress').innerHTML='<h2>假如股票同时下跌</h2><p>当前美元回撤 '+pct(p.dd===0?0:-p.dd)+'。按目标仓位测算冲击后的峰值回撤。</p>'+table(['股票下跌','新增损失','账户回撤'],p.shocks.map(x=>[pct(x.loss,0),usd(x.lossUsd),'<b class="'+(x.dd>.2?'neg':'')+'">'+pct(-x.dd,2)+'</b>']))+
 '<p class="note">'+(risk?'本方案把可动用的 18% 风险空间除以 60%，在净值高点时股票上限 30%。接近满额时，股票瞬间下跌 70% 可能让账户回撤超过 20%。':'严格档按股票全损估算，净值高点时股票上限 18%。')+' 跳空、流动性与执行延迟仍可能突破目标。</p><p class="note">首次入金参考 '+r.fx.date+' 的 ECB 汇率，每美元 '+fmt(r.fx.rate,4)+' 元。未计换汇费，账户按实际到账美元修改。收益和回撤均按美元计算。</p>'
 watchlist(p);if($('dialog').open)detail(detailTicker)
}
const watched=['GOOGL','NVDA','TSLA']
const mult=x=>x==null?'—':fmt(x,2)+'×'
function watchlist(p){
 const when=p.schedule[p.phase-1]
 const info=p.ready?'到账已确认 · 复核最新结果':'尚未进入本批窗口 · 当前可新增 $0'
 $('watch').innerHTML='<div class="split"><h2>'+info+'</h2><button data-tab="value" class="plain">估值排名与特斯拉期权 ↗</button></div>'+
 '<p>第 '+p.phase+' 批 · '+when.review+' 美东收盘复核，最早 '+when.trade+' 观察买入。'+(p.ready?'成交前检查实际余额、成本与报价。':'以下均为假设今天的信号持续到复核日的预演。')+'</p>'+
 '<div class="steps">'+watched.map(t=>{
   const a=r.assets[t],l=p.lines[t]
   return '<button class="date pick" data-t="'+t+'"><b>'+t+'　'+usd(l.target)+'</b><small>PE '+mult(a.multiples.pe)+'　·　波动 '+pct(a.vol)+'</small><small>'+(l.target?(p.style==='focus'&&a.focus>.75*a.weight?'含偏好加仓':'原规则入选'):'观察 · 暂无目标仓位')+'</small></button>'
 }).join('')+'</div>'
}
function valueDetail(t){
 const a=r.assets[t],m=a.multiples,f=a.sec
 const basis=(plan?.style==='focus'&&a.focus>.75*a.weight)?'<p>原策略占股票预算 '+pct(a.weight,2)+'，按 75% 缩放后加上你的偏好额度，当前合计 '+pct(a.focus,2)+'。估值排名不参与定仓。</p>':''
 return basis+'<h3>估值交叉检查</h3><p>PE '+mult(m.pe)+'　PS '+mult(m.ps)+'　PB '+mult(m.pb)+'　市值 / 营业利润 '+mult(m.priceOp)+'</p>'+
 (m.cap?'<small>按 '+f.sharesDate+' 的 '+fmt(f.shares/1e8)+' 亿股估算市值 '+fmt(m.cap/1e8)+' 亿美元。'+(m.fcf!=null?'滚动经营现金流减资本开支 '+fmt(m.fcf/1e8)+' 亿美元，约占市值 '+pct(m.fcfYield,2)+'。':'')+'</small>':'')+
 (t==='TSLA'?'<p>期权到期损益请见「估值实验」。技术进步到规模盈利之间的时间很难确定。</p>':'')
}
function valuationPage(){
 const key=$('mix').value,items=Object.keys(r.assets).filter(t=>t!=='SPY')
 const names={mix:'50 / 30 / 20',pe:'仅 PE',noBook:'去掉 PB',eligible:'同池等权'}
 const rows=items.filter(t=>r.assets[t].points).sort((a,b)=>r.assets[b].points[key]-r.assets[a].points[key]||a.localeCompare(b))
 const score=t=>r.assets[t].points?.[key]
 const rank=t=>1+rows.filter(u=>score(u)>score(t)+1e-9).length
 $('compare').innerHTML='<p>'+rows.length+' / '+items.length+' 家具备三个可比正倍数。每项从便宜到贵映射到 100 至 0 分，再按权重合成。分数只表示相对便宜程度，不代表预期涨幅或仓位。</p><div class="steps">'+watched.map(t=>'<button class="date pick" data-t="'+t+'"><small>'+t+'　·　'+names[key]+'</small><b>'+(score(t)==null?'缺项':'第 '+rank(t)+' 名　'+fmt(score(t),1)+' 分')+'</b></button>').join('')+'</div>'
 $('ranking').innerHTML=table(['序位 / 公司','相对估值分','PE','PS','PB','营业利润率','现金流 / 市值','财报期末'],rows.map(t=>{
    const a=r.assets[t],m=a.multiples
    return stockrow(t,[rank(t)+'　'+sym(t),'<b class="pos">'+fmt(score(t),1)+'</b>',mult(m.pe),mult(m.ps),mult(m.pb),pct(a.margin),pct(m.fcfYield,2),a.sec.end])
 }))+'<p>缺少可比正倍数的公司不参与三组排名。'+items.filter(t=>!r.assets[t].points).map(t=>t+' 缺 '+['pe','ps','pb'].filter(k=>!r.assets[t].multiples[k]).join(' / ').toUpperCase()).join('，')+'。</p>'+
 '<p class="note">PE 使用过去四季近似稀释 EPS。PS 用估算市值除以滚动收入，PB 除以最近一期归属股东权益。市值使用期末股数或同一申报封面股数，多类别股份按单一报价近似。现金流取滚动经营现金流减购建资产支出，口径可能与公司定义不同。PE 会受非经营收益影响，PS 忽略利润率，PB 易受回购和无形资产影响。财报仅取 10-Q / 10-K，可能滞后于业绩快报。</p>'
 const c=r.coverage
 $('valueTest').innerHTML='<div class="split"><h2>同池检验 · 美元账户</h2>'+tag(r.curves.dates[0]+' 至 '+r.date)+'</div>'+
 plot(r.curves,[[key,names[key]],['eligible','同池等权']])+
 table(['每月重选','年化收益','最大回撤','最差 252 日','年均交易额 / 净值'],Object.entries(names).map(([k,n])=>{const x=r.stats[k];return [(k===key?'● ':'')+n,pct(x.cagr,2),pct(x.dd,2),pct(x.worst,2),fmt(x.turnover,2)+' 倍']}))+
 '<p>月末选最便宜的五家等权，下一交易日收盘执行。对照组持有全部可比公司。'+c.n+' 次信号，每期 '+c.min+' 至 '+c.max+' 家。全部使用严格预算，净值高点最多 18% 投入股票，现金零利息，单边成本 0.30%。</p><p class="note">历史每期使用当时已披露并滞后一天的财务数据。现有股票池带有幸存者偏差，早期样本较小。估值实验独立运行，不会修改首页金额。累计收益图与年化收益表的口径不同。</p>'
 payoff()
}
function payoff(){
 const e=s.example
 $('options').hidden=!e
 if(!e)return
 const net=plan?.nav,price=+$('expiry').value,call=e.low[1]*100,spread=Math.round((e.low[1]-e.high[0])*100)
 const gross=Math.max(price-380,0)*100,short=Math.max(price-450,0)*100
 $('underlying').textContent=usd(price)
 $('terms').innerHTML='Nasdaq 单一历史快照，标的时间 '+e.stamp+'，股价 '+usd(e.spot)+'。到期日 '+e.expiry+'。380 看涨买卖盘 '+e.low.map(usd).join(' / ')+'，450 看涨 '+e.high.map(usd).join(' / ')+'。按买入付卖价、卖出收买价，标准合约每张 100 股。'
 const line=(name,cost,be,profit)=>[name,usd(cost),net?pct(cost/net,2):'—',usd(be),'<b class="'+(profit<0?'neg':'pos')+'">'+usd(profit)+'</b>']
 $('payoff').innerHTML=table(['一组头寸','投入 / 最大亏损','占账户','到期盈亏平衡','到期盈亏'],[line('1 股 TSLA',e.spot,e.spot,price-e.spot),line('380 看涨',call,380+call/100,gross-call),line('380 / 450 看涨价差',spread,380+spread/100,gross-short-spread)])+
 '<p>标的上涨仍可能亏损。价差封顶收益 '+usd(7000-spread)+'，含卖出腿，可能提前被指派。上述最大亏损按两腿完整结算估算，不含手续费、税费和行权资金风险。持有到期时间可能长于用款期限。</p><p class="note">期权未通过第二来源交叉验证，报价可能延迟或过时，不用于仓位与下单。'+link('https://www.optionseducation.org/strategies/all-strategies/long-call','看涨期权')+'　'+link('https://www.optionseducation.org/strategies/all-strategies/bull-call-spread-debit-call-spread','看涨价差')+'</p>'
}
$('mix').onchange=valuationPage
$('expiry').oninput=payoff
function pool(){
 let k=$('sort').value
 const rows=Object.keys(r.assets).filter(t=>t!=='SPY').sort((a,b)=>((r.assets[b][k]??-Infinity)-(r.assets[a][k]??-Infinity))*(k==='vol'?-1:1))
 $('pool').innerHTML=table(['标的','用途','收盘 $','营收同比','营业利润率','市盈率约','半年','偏离均线','63 日波动','得分'],rows.map(t=>{
  const a=r.assets[t]
  return stockrow(t,[sym(t),tag(label(a),!a.weight),fmt(a.close),num(a.growth),pct(a.margin),a.val?fmt(a.val.pe,1):'—',num(a.half),num(a.trend),pct(a.vol),a.score?fmt(a.score,1):'—'])
 }))+'<p class="note">得分用于通过筛选后的趋势排序，不能替代入选条件。10-K 按全年，10-Q 按单季，各公司期间可能不同。大幅一次性损益可能扭曲市盈率。IBM、KLAC 等如无可比营业利润数据，不做填充。</p>'
}
function detail(t){
 if(!r)return
 detailTicker=t
 const a=r.assets[t],f=a.sec,l=plan?.lines[t],msg=r.id==='20261215T144326-focus'?notes[t]:null
 $('name').textContent=a.name+'  /  '+t
 $('detail').innerHTML=tag(label(a),!a.weight)+'　'+a.group+'　'+r.date+' 收盘 <b>'+usd(a.close)+'</b>'+
 '<div class="grid info">'+cell('目标额度',l?usd(l.target):'暂停')+cell(plan?.ready?'本批预算':'本批预演',l?usd(l.buy):'暂停')+cell('半年收益',pct(a.half))+cell('63 日波动',pct(a.vol))+'</div>'+
 valueDetail(t)+(msg?'<p>'+msg[0]+' '+link(msg[1],'原文')+'</p>':'')+
 '<h3>选股依据</h3><p>基础仓'+(a.basic?'通过':'未通过')+'，趋势仓'+(a.tilt?'通过':('未通过，'+a.reasons.join('、')))+'。近半年相对 SPY 差值 '+fmt(100*a.excess,2)+' 个百分点，复权价偏离 200 日均线 '+pct(a.trend)+'，均线折算约 '+usd(a.line)+'。均线随行情移动。</p>'+
 '<p>基础仓要求营收增长、营业利润率至少 10%、同比下滑不足 10 个百分点、年化波动不高于 50%。趋势仓放宽波动上限至 70%，另须站上 200 日线且半年跑赢 SPY。</p>'+
 (f?'<h3>'+f.end+(f.form==='10-Q'?' 单季':' 全年')+' · '+link(f.url,f.form)+'</h3><p>营收 '+fmt(f.sales/1e8)+' 亿美元，同比 '+pct(f.growth)+'。营业利润率 '+pct(f.margin)+'，上年同期 '+pct(f.marginPrior)+'。'+(a.val?'滚动市盈率约 '+fmt(a.val.pe,1)+' 倍，按稀释 EPS '+usd(a.val.eps)+' 拼接估算。'+link(a.val.annual,'年报'):'没有可比的正滚动每股收益。')+'</p><small>'+f.filed+' 披露。财报口径可能滞后于公司业绩快报。</small>':'<p>缺可比的 SEC 营业利润记录，未配置。</p>')+
 '<h3>近 252 日美元总回报</h3>'+plot({dates:r.dates,...r.prices},[[t,t],['SPY','SPY']],252)+'<p class="note">自 '+a.from+' 起最差滚动 252 日 '+pct(a.lowYear)+'，单股最大回撤 '+pct(a.drawdown)+'。本股行情核对 '+a.days+' 日。</p>'
 if(!$('dialog').open)$('dialog').showModal()
 $('dialog').scrollTop=0
}
function tests(){
 const names={focusReserve:'偏好组合 · 严格预算',focusStress:'偏好组合 · 60% 压力',equalReserve:'科技池等权 · 严格预算',stress:'组合 · 60% 压力',equalStress:'等权 · 同压力',tiltStress:'只选趋势 · 同压力',reserve:'组合 · 严格预算',equalReserve:'等权 · 严格预算',full:'组合 · 无回撤约束',equal:'科技池等权 · 满仓',SPY:'持有 SPY'}
 const z=r.curves
 $('perf').innerHTML='<div class="split"><h2>美元累计收益</h2>'+tag('模拟 · '+z.dates[0]+' 至 '+r.date)+'</div>'+
 plot(z,[['stress','组合 · 60% 压力'],['equalStress','科技股等权 · 同压力'],['reserve','组合 · 严格预算']])+
 table(['策略','年化收益','最大回撤','最差 252 日','年均交易额 / 净值'],Object.entries(names).map(([k,n])=>{let v=r.stats[k];return [n,num(v.cagr),pct(v.dd,2),pct(v.worst,2),fmt(v.turnover,2)+' 倍']}))+
 '<p>原策略压力档年化 '+pct(r.stats.stress.cagr,2)+'，等权同压力 '+pct(r.stats.equalStress.cagr,2)+'。组合的最大回撤发生于 '+r.stats.stress.peak+' 至 '+r.stats.stress.bottom+'。成本从单边 0.30% 升至 0.80% 后，组合年化为 '+pct(r.stats.stress.higherFee,2)+'。</p>'
 $('method').innerHTML='<h2>策略与局限</h2><h3>一、基础筛选占股票预算的 70%</h3><p>营收同比增长，营业利润率 ≥ 10%，同比下降不足 10 个百分点，63 日年化波动 ≤ 50%。候选等权，单只上限为基础仓 15%，同一行业最多 40%。</p><h3>二、趋势加权占 30%</h3><p>财务门槛相同，波动上限 70%，半年跑赢 SPY 且高于 200 日均线。按半年超额收益 25%、跳过最近一月的相对动量 15%、营收增长 20%、营业利润率 20%、低波动 20% 的横截面排名加权。选最多六家、同行业最多两家，再按波动率倒数分配。单只占趋势仓不超过 30%，同组不超过 45%。</p><h3>三、按美元净值峰值控制回撤</h3><p>风险空间为当前净值减去历史峰值的 82%，负数按零算。压力档除以 60%，严格档除以 100%，得到股票预算上限。月末复核，每日收盘检查，若权重超上限 2 个百分点以上，回测于下一交易日收盘减仓。页面没有自动交易能力。</p><h3>四、机器学习只作对照</h3><p>滚动岭回归使用最近 36 至 60 个结果已知的月份，预测三个月相对 SPY 的收益。检验 '+r.model.n+' 个有重叠的月份，预测误差 '+fmt(r.model.rmse*100)+' 个百分点，零超额基准 '+fmt(r.model.zero*100)+' 个百分点。不据此自动调权。</p><h3>哪些结果不能外推</h3><p>此处用目前挑选的科技公司回看历史，等权组也有幸存者偏差。实际可用标的随数据覆盖变化。组合比例在查看历史结果后制定，缺乏独立前瞻验证。财报至少滞后一日，月末信号下个交易日收盘执行。假设可买碎股、美元现金零利息，不计税、入金费用与三批建仓，历史最大回撤非未来上限。</p>'
}
function sources(){
 const raw=s.sources,assets=Object.entries(r.assets),files=Object.entries(raw.files).sort()
 $('sources').innerHTML='<div class="split"><h2>原始数据</h2><button id="download">导出来源清单 ↓</button></div><p>批次 '+esc(r.id)+'，美东收盘 '+r.date+'，取得 '+files.length+' 份文件。ECB 参考汇率 '+fmt(r.fx.rate,4)+'，Yahoo 复核 '+fmt(r.fx.check,4)+'，仅首次试算入金使用。SPY 只作基准。</p><p>Nasdaq 与 Yahoo 最新收盘相差超过 0.011 美元则停用。仅 Nasdaq 晚一个交易日时，按同一阈值核验 Yahoo 与 Stock Analysis（SA），要求当日成交量为正。历史价差超过 0.1% 或 Nasdaq 交易量异常时需第三方支持。长期数据未通过校验时，只能对最近 1,200 日重新做完整检查，仍不通过则不发布。来源可能共享上游，文件摘要不能证明行情绝对真实。</p>'+
 table(['证券','起始日期','Yahoo USD','Nasdaq USD','第三方天数','SEC 申报'],assets.map(([t,a])=>[t,a.from,fmt(a.close),a.nasdaq==null?'延迟 · SA '+fmt(a.alternate):fmt(a.nasdaq),a.checked,a.sec?link(a.sec.url,a.sec.filed):'—']))+
 assets.map(([t,a])=>(a.shortReason?'<p>'+t+' 仅用近期窗口。'+esc(a.shortReason)+'</p>':'')+a.issues.map(b=>'<p>'+t+' '+b.date+' 收盘争议。Nasdaq '+b.nasdaq+'，Yahoo '+fmt(b.yahoo)+'，Stock Analysis '+b.other+'，采用后两者交叉支持的数据。</p>').join('')).join('')+
 '<details><summary>查看全部来源链接及校验摘要</summary>'+table(['远程来源','抓取时间 UTC','SHA-256 前 16 位'],files.map(([n,f])=>[link(f.url,n),esc(f.received.slice(0,19)),esc(f.sha256.slice(0,16))]))+'</details>'
 $('download').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(raw,null,2)],{type:'application/json'}));a.download=r.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)}
}
function show(){
 for(const k in titles)$(k).hidden=!r||page!==k
 $('title').textContent=titles[page]
 document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===page))
 if(!r)return
 if(page==='all')pool();if(page==='value')valuationPage()
 if(page==='test')tests()
 if(page==='audit')sources()
}
async function post(action,body){
 const res=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
 const data=await res.json();if(!res.ok)throw Error(data.error);return data
}
async function compute(){
 if(!s?.valid)return
 const id=++seq
 try{
  const nav=+$('nav').value
  const held=Object.fromEntries([...document.querySelectorAll('#holds input')].map(a=>[a.id.slice(2),+a.value]))
  const o=await post('plan',{id:r.id,nav,peak:+$('peak').value||nav,protected:+$('protected').value,mode:$('mode').value,style:$('style').value,funding:$('funding').value,funded:$('funded').value==='1',phase:+$('phase').value,held})
  if(id!==seq)return
  plan=o;portfolio();if(page==='value')payoff();warn()
 }catch(e){if(seq===id){clearPlan(e.message);warn(e.message)}}
}
async function load(){
 clearTimeout(timer)
 try{
  s=await fetch('/api/state').then(v=>v.json());r=s.report
  $('stamp').textContent=s.busy?'更新中':s.valid?r.date+' 收盘':'等待核验'
  $('refresh').disabled=s.busy
  if(r&&!$('holds').children.length){
   $('nav').value=Math.floor(100000/r.fx.rate*100)/100
   $('holds').innerHTML=Object.keys(r.assets).filter(t=>t!=='SPY').map(t=>'<label>'+t+'<input type="number" min="0" id="h_'+t+'" value="0"></label>').join('')
  }
  show()
  if(!s.valid){++seq;const msg=s.busy?'更新中，暂时只可回看。':s.error;clearPlan(msg);warn(msg)}
  else await compute()
 }catch(e){++seq;s={valid:false};clearPlan(e.message);warn('暂时无法读取有效快照，请检查本机服务。');$('refresh').disabled=false}
 timer=setTimeout(load,s?.busy?5000:60000)
}
document.addEventListener('click',e=>{
 const tab=e.target.closest('[data-tab]'),row=e.target.closest('[data-t]')
 if(tab){page=tab.dataset.tab;show()}
 if(row)detail(row.dataset.t)
})
$('search').onsubmit=e=>{
 e.preventDefault();if(!r)return
 const v=$('query').value.toLowerCase().trim(),hits=Object.keys(langs).filter(t=>!new RegExp('(^|[^a-z])goog([^a-z]|$)').test(v)&&(new RegExp('(^|[^a-z])'+t.toLowerCase()+'([^a-z]|$)').test(v)||langs[t].split(' ').some(z=>v.includes(z))))
 if(hits.length!==1||/谷歌 *c/.test(v)){warn('每次可查一家已覆盖公司。谷歌仅覆盖 A 类 GOOGL。请到个股比较查看完整列表。');return}
 if(s.valid)warn();detail(hits[0])
}
$('close').onclick=()=>$('dialog').close()
$('sort').onchange=pool
document.querySelector('.control').oninput=()=>{++seq;clearTimeout(tick);clearPlan('计算中');tick=setTimeout(compute,200)}
$('reset').onclick=()=>{$('nav').value=Math.floor(100000/r.fx.rate*100)/100;$('protected').value=0;$('peak').value='';$('mode').value='reserve';$('style').value='focus';$('funding').value=r.earliest;$('funded').value='0';$('phase').value=1;document.querySelectorAll('#holds input').forEach(a=>a.value=0);compute()}
$('refresh').onclick=async()=>{try{$('refresh').disabled=true;const a=await post('update',{});await load();if(!a.started&&!s.busy)warn('请在上次更新 90 秒后重试。')}catch(e){warn(e.message);$('refresh').disabled=false}}
if(location.search==='?legacy=1')load()
else location.replace('/forward')
