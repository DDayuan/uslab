'use strict';
const $ = id=>document.getElementById(id)
const fmt=(x,n=2)=>x.toLocaleString('zh-CN',{minimumFractionDigits:n,maximumFractionDigits:n})
const money=x=>'¥'+fmt(x,x%1?2:0)
const pct=(x,n=1)=>(x>0?'+':'')+fmt(100*x,n)+'%'
const ratio=x=>fmt(100*x,1)+'%'
const points=x=>(x>0?'+':'')+fmt(100*x,1)+' 个百分点'
const tone=x=>x<0?'down':'up'
const esc=s=>String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]))
const link=(url,label)=>'<a target="_blank" rel="noreferrer" href="'+esc(url)+'">'+esc(label)+' ↗</a>'
const table=(cols,rows)=>'<div class="scroll"><table><thead><tr>'+cols.map(v=>'<th>'+v+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr '+(r.attr||'')+'>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>'
const metric=(label,num,color='')=>'<div class="metric"><small>'+label+'</small><b class="'+color+'">'+num+'</b></div>'
const badge=(label,pass=false)=>'<span class="tag '+(pass?'pass':'')+'">'+label+'</span>'
const line=(label,color)=>'<span><i class="dot" style="background:'+color+'"></i>'+label+'</span>'
const btns=(sel,fn)=>document.querySelectorAll(sel).forEach(el=>el.onclick=()=>fn(el))
const dateCN=d=>new Date(d).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
const pine='#08765d', slate='#88979f',amber='#c28035'
let state, r, focus='GOOGL', period=252, tab='main', pending=0, timer, slow, stamp=0
let charts={}
function notice(msg=''){$('status').textContent=msg;$('status').hidden=!msg}
async function post(path,obj){
 const res=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)})
 const data=await res.json()
 if(!res.ok)throw Error(data.error||'本地服务暂不可用')
 return data
}
function graph(id,dates,lines,n){
 const el=$(id), cv=el.querySelector('canvas'), tip=el.querySelector('div')
 const start=Math.max(0,n?dates.length-n-1:0)
 const ds=dates.slice(start)
 const tracks=lines.map(([name,c,v])=>({name,c,v:v.slice(start).map(x=>100*(x/v[start]-1))}))
 function draw(mouse=null){
  const W=cv.clientWidth,H=cv.clientHeight,dpr=window.devicePixelRatio||1
  if(!W||!H)return
  cv.width=W*dpr;cv.height=H*dpr
  const g=cv.getContext('2d');g.scale(dpr,dpr)
  const L=5,R=W-54,T=19,B=H-28,last=ds.length-1
  const values=tracks.flatMap(z=>z.v),lo=Math.min(...values),hi=Math.max(...values)
  const base=Math.pow(10,Math.floor(Math.log10((hi-lo||1)/4)))
  const step=[1,2,2.5,5,10].map(k=>base*k).find(k=>k>=(hi-lo)/4)||base*10
  const top=Math.ceil(hi/step)*step, bottom=Math.floor(lo/step)*step
  const X=j=>L+j/last*(R-L),Y=v=>T+(top-v)/(top-bottom||1)*(B-T)
  g.font='11px Segoe UI, sans-serif'
  for(let x=bottom;x<=top+1e-6;x+=step){
   g.beginPath();g.moveTo(L,Y(x));g.lineTo(R,Y(x));g.strokeStyle=Math.abs(x)<1e-5?'#c3d1cc':'#e9eeeb';g.stroke()
   g.fillStyle='#71827b';g.fillText(+x.toFixed(1)+'%',R+9,Y(x)+4)
  }
  const count=W<460?3:5
  for(let i=0;i<=count;i++){
   const k=Math.round(i/count*last)
   g.textAlign=i===0?'left':i===count?'right':'center'
   g.fillText(ds[k].slice(0,7).replace('-','/'),X(k),H-6)
  }
  ;[...tracks].reverse().forEach(z=>{
   g.beginPath();z.v.forEach((v,i)=>i?g.lineTo(X(i),Y(v)):g.moveTo(L,Y(v)))
   g.lineWidth=z===tracks[0]?2:1.5;g.strokeStyle=z.c
   if(z.c===slate)g.setLineDash([5,3]);g.stroke();g.setLineDash([])
   if(z===tracks[0]&&id==='history'){
    g.lineTo(R,B);g.lineTo(L,B);g.closePath()
    const grad=g.createLinearGradient(0,T,0,B);grad.addColorStop(0,'#17997a23');grad.addColorStop(1,'#17997a02');g.fillStyle=grad;g.fill()
   }
  })
  const k=mouse===null?last:Math.max(0,Math.min(last,Math.round((mouse-L)/(R-L)*last)))
  tip.hidden=mouse===null
  if(!tip.hidden){
   g.beginPath();g.moveTo(X(k),T);g.lineTo(X(k),B);g.lineWidth=1;g.strokeStyle='#9daea7';g.stroke()
   tip.innerHTML=ds[k]+tracks.map(z=>'<br>'+z.name+' &nbsp; '+pct(z.v[k]/100,2)).join('')
   tip.style.left=(X(k)>W*.52?Math.max(0,X(k)-tip.offsetWidth-12):X(k)+11)+'px'
  }
  tracks.forEach(z=>{g.fillStyle=z.c;g.beginPath();g.arc(X(k),Y(z.v[k]),3.4,0,2*Math.PI);g.fill()})
 }
 cv.onpointermove=e=>draw(e.clientX-cv.getBoundingClientRect().left)
 cv.onpointerleave=()=>draw()
 charts[id]=draw;draw()
}
function chart(){
 const h=r.history, tracks=[[focus,pine,h[focus]]]
 if(focus!=='SPY')tracks.push(['SPY',slate,h.SPY])
 const a=Math.max(0,period?h.dates.length-period-1:0)
 $('legend').innerHTML=tracks.map(([t,c,v])=>line(t+' <b>'+pct(v.at(-1)/v[a]-1)+'</b>',c)).join('')+'<small>人民币累计收益</small>'
 graph('history',h.dates,tracks,period)
}
function stock(){
 const x=r.assets[focus], spy=focus==='SPY', f=x.features, picked=r.model.rule.includes(focus)
 const tag=spy?badge('宽基基准',true):picked?badge('规则入选',true):badge('未入选')
 $('stock').innerHTML='<div class="split"><div><div class="quoteTitle"><h2>'+x.name+'</h2><span class="ticker">'+focus+'</span></div><div class="badges">'+tag+'<small>'+(spy?'核心仓研究':'动量排名 '+x.rank+' / 8')+'</small></div></div><div class="right"><div class="price">$'+fmt(x.close)+'</div><small>美东 '+r.date+' 收盘</small></div></div>'
 $('metrics').innerHTML=metric('近一年 · 美元',pct(x.ret12),tone(x.ret12))+metric('近一年 · 人民币',pct(x.cny12),tone(x.cny12))+metric('63 日年化波动',ratio(f[3]))+metric('最差 252 日 · 人民币',pct(x.worst),'down')
 chart()
 const filters=['12−1 月相对动量','半年相对收益','偏离 200 日均线']
 const tests=filters.map((item,i)=>'<div><small>'+item+'</small><b class="'+tone(f[i])+'">'+(f[i]>0?'+':'')+fmt(100*f[i],1)+(i===2?'%':' pp')+'</b><span>'+(f[i]>0?'通过':'未通过')+'</span></div>').join('')
 let summary=spy?'SPY 用作宽基核心仓和对照，不参加个股排名。指数同样可能出现较大回撤。':
    (picked?'三项都为正，按动量排进合格股票前两名。':f.slice(0,3).every(v=>v>0)?'三个指标都为正，但没有排进合格股票前两名。':'未通过'+filters.filter((v,i)=>f[i]<=0).join('、')+'。')+
    ' 近半年美元总收益为 '+pct(x.ret6)+'，同期 SPY 为 '+pct(r.assets.SPY.ret6)+'，相差 '+points(f[1])+'。'
 const sec=x.filing
 let financial=sec?'<div class="story"><p><b>SEC 披露 · '+(sec.form==='10-Q'?'单季':'全年')+'净利润</b>　'+link(sec.url,sec.form)+'<br>截至 '+sec.end+'，净利润 '+fmt(sec.income/1e8)+' 亿美元，上年同期 '+fmt(sec.prior/1e8)+' 亿美元'+(sec.prior>0?'，同比 '+pct(sec.income/sec.prior-1):'')+'。'+sec.filed+' 披露。利润可能含一次性项，仅用于复核，未用于历史排序。</p></div>':
 (spy?'':'<div class="story"><p>缺少近期同口径 SEC 数据，暂停该个股的新增额度。</p></div>')
 $('reason').innerHTML='<h2>'+focus+' 的判断依据</h2><p>'+summary+'</p>'+(spy?'':'<div class="rule">'+tests+'</div><small>pp 为百分点。12−1 月动量比较 252 日前至 21 日前的收益，跳过最近一个月。均线与动量均基于美元复权价。</small>')+
 '<div class="story"><p><b>如果一年内要用钱</b>　样本中最差的 252 个交易日为 '+x.worstFrom+' 至 '+x.worstTo+'，人民币总收益 '+pct(x.worst,2)+'。所有滚动一年窗口中有 '+ratio(x.lossFreq)+' 亏损。这些区间互相重叠，不能当作未来的亏损概率。</p><p>全段人民币最大回撤 '+pct(x.dd)+'，按收盘估值。现金需求、汇率与单一公司的意外事件均可能改变结果。</p></div>'+financial
 const rows=Object.entries(r.assets).sort((a,b)=>(a[1].rank||0)-(b[1].rank||0)).map(([t,z])=>{
  let row=['<button><b>'+t+'</b></button><small>'+z.name+'</small>','$'+fmt(z.close),pct(z.ret6),pct(z.features[2]),pct(z.cny12),t==='SPY'?'基准':r.model.rule.includes(t)?badge('入选',true):'观察']
  row.attr='data-t="'+t+'" class="'+(t===focus?'selected':'')+'"';return row
 })
 $('universe').innerHTML=table(['标的','收盘','半年 USD','偏离均线','一年 CNY','规则'],rows)+'<p class="foot">8 家预选公司，按 12−1 月相对动量排序。入选表示达到研究条件，不代表适合当前资金。</p>'
 btns('[data-t]',b=>{$('query').value=b.dataset.t;analyze();window.scrollTo({top:0,behavior:'smooth'})})
}
function decision(p){
 const item=p.lines[focus],blocked=p.blocked
 const own=p.budget-p.available
 const date=r.reviews[0]
 const preview=r.model.preview
 const holding=Object.values(p.lines).some(l=>l.held>0)
 const verdict=blocked?'暂不新增美股':p.add===0?'暂无新增额度':preview?'月中试算，等待复核':'月末试算，分批复核'
 const desc=p.reasons.join('')||'长期资金假设下，优先配置宽基，每只个股最多占股票预算的 5%。'
 $('decision').innerHTML='<div class="split"><span class="eyebrow">配置结论</span><span class="badge">'+(blocked?'保留流动性':'条件试算')+'</span></div><h2>'+verdict+'</h2><p>'+esc(desc)+'</p><div class="split summary"><div><small>'+focus+' 新增上限</small><div class="money">'+money(item.gap)+'</div></div><div><small>预留人民币</small><div class="money">'+money(p.cash)+'</div></div></div><div class="meter"><i style="width:'+100*(own+p.add)/p.budget+'%"></i></div><div class="split"><small>美股 '+ratio((own+p.add)/p.budget)+'</small><small>现金 '+ratio(p.cash/p.budget)+'</small></div>'
 const lines=Object.entries(p.lines).filter(([t,z])=>z.gap>0||z.held>0||t===focus).map(([t,z])=>[t,money(z.gap),money(z.first),z.whole])
 $('trade').innerHTML='<h2>何时再看</h2><p><b>'+date.asof+' 美股收盘后复核</b></p><p>'+(blocked?'当前不安排买入。先确认用款时间和能承担的亏损，再评估月末信号。':'月末复核通过后，最早在 '+date.trade+' 观察首批。以下为按当前快照估算的含费预算，仅供模拟。')+'</p>'+
 table(['代码','可新增','首批','整股约'],lines)+'<p class="foot">累计新增 '+money(p.add)+'，压力亏损约 '+money(p.stress)+(p.limit?'，设定预算 '+money(p.limit):'')+'。'+(holding?'如存在未覆盖持仓，请单独评估组合风险。':'')+'</p>'+
 '<details><summary>查看分批和暂停规则</summary><p class="foot">未来三次复核日为 '+r.reviews.map(d=>d.asof).join('、')+'（美东）。每次先更新数据和持仓。首批上限是本次缺口的 1/3，后两次各不超过最初缺口的 1/3 和当期剩余缺口，向下取整。记录原始额度，重新试算会按新缺口重新分三批。</p><p class="foot">信号落选、最新价格失核或期限缩短就停止加仓，复核是否减仓。整股数按收盘价、ECB 参考汇率和 0.15% 假设成本估算，零股数可等待或留现金。实际成交价与换汇价可能不同。</p></details>'+
 '<details><summary>仓位是怎么算的？</summary><p class="foot">至少 5 年且明确风险预算才试算。假设宽基跌 50%、个股跌 70%、美元兑人民币再跌 10%，组合股票部分压力损失为 56.8%。股票预算比例取可承受亏损比例 ÷ 56.8% 与 80% 中较低者，90% 配 SPY，两只合格个股各 5%，空缺留现金。这些是人为压力参数，非损失上限。未穿透 SPY 成分股重叠。</p></details>'
}
function hidePlan(text){
 $('decision').innerHTML='<h2>已暂停试算</h2><p>'+esc(text)+'</p>'
 $('trade').innerHTML='<h2>暂无买入安排</h2><p>核对输入、来源和最新交易日后再试。</p>'
}
async function analyze(){
 const seq=++pending
 if(!state?.valid){hidePlan('数据待重新核验。');return}
 const held=Object.fromEntries([...document.querySelectorAll('#holds input')].map(b=>[b.id.slice(2),Number(b.value)]))
 const total=Object.values(held).reduce((a,b)=>a+b,0)
 $('heldTitle').textContent='已有持仓 · '+(total?money(total):'空仓')
 const req={query:$('query').value,budget:+$('budget').value,risk:+$('risk').value,horizon:$('horizon').value,held,id:r.id}
 try{
  const p=await post('plan',req)
  if(seq!==pending)return
  focus=p.ticker;stock();decision(p);notice()
 }catch(e){if(seq===pending){notice(e.message);hidePlan(e.message)}}
}
function modeling(){
 const c=r.curves,e=r.evaluation,m=r.model,items=[['rule','动量规则',pine],['shadow','滚动岭回归',amber],['spy','持有 SPY',slate]]
 $('backHead').innerHTML='<div class="split"><h2>累计收益 · 人民币</h2><small>'+c.dates[0]+' 至 '+r.date+'</small></div><div class="legend">'+items.map(([k,name,color])=>line(name+' '+pct(r.perf[k].return),color)).join('')+'</div>'
 graph('back',c.dates,items.map(([k,name,col])=>[name,col,c[k]]),0)
 $('results').innerHTML=table(['对照组','年化收益','最大回撤','年均交易额 / 净值','成本提高至 0.50% 后年化'],items.map(([k,name])=>{
  const v=r.perf[k];return [name,pct(v.cagr,2),pct(v.dd,2),fmt(v.turnover)+' 倍',pct(v.highCost,2)]
 }))+'<p class="foot">使用美元复权价与 ECB 参考汇率，初始净值为 1。每次单边交易成本假设 0.15%，含首次建仓，不计税、现金利息和期末清仓。基准买入持有。规则与模型均模拟 90% SPY 加两个 5% 个股名额，空缺留人民币现金，按月再平衡。</p>'
 $('learn').innerHTML='<div class="split"><h2>模型能否改善判断？</h2>'+badge('仅观察')+'</div><h3>预测得到验证的月份 · '+e.months+' 个</h3><p>预测未来约三个月相对 SPY 的美元超额收益。滚动模型的均方根误差为 '+fmt(e.rmse*100)+' 个百分点，始终预测零超额为 '+fmt(e.zero*100)+' 个百分点。差异 '+fmt(Math.abs(e.rmse-e.zero)*100)+' 个百分点，样本重叠且选股范围有限，不足以证明模型能稳定跑赢。</p>'+
 '<h3>当前拟合</h3><p>'+m.rows+' 条公司月度观测，已知结果截至 '+m.lastOutcome+'。本批共拟合 '+r.fits+' 次（含当期），标准化和系数只从各期训练样本估计。</p>'+
 table(['标准化特征','回归系数'],r.features.map((f,i)=>[f,fmt(m.beta[i],4)]))+
 '<p class="foot">当前规则观察 '+(m.rule.join(' / ')||'无')+'，在相同过滤条件下模型观察 '+(m.shadow.join(' / ')||'无')+'。未经独立验证，模型不接管配置。</p>'
 $('limits').innerHTML='<h2>如何检验，哪里会失效</h2><h3>01　按时间向前推</h3><p>每个月末用最近 36 至 60 个已兑现月份重新训练。月末收盘后计算信号，下个交易日收盘模拟成交。标签从该成交日延伸到第三个后续月末的下一交易日。月中预览不计入历史交易。</p><h3>02　历史模拟与个人计划分开</h3><p>这里检验的是股票组合，未叠加个人期限、风险预算、三批入场、整股约束或今日 SEC 财务检查。实际情景不能直接套用这些收益。</p><h3>03　防止误读</h3><p>手选的是今天仍存在的大公司，有幸存者偏差和行业偏向。当前供应商可能已更正历史，复权依赖供应商。未获得当年的数据快照，时间顺序检验不能替代独立实盘验证。</p><h3>04　更新与复盘</h3><p>服务运行期间每两分钟核对美股收盘日。新收盘后拉取新快照，重跑校验、滚动拟合与比较。可在数据审计导出来源，所有权重与信号保存在本地 models.json。</p>'
}
function auditPage(){
 const f=r.fx,m=state.manifest,all=Object.entries(r.assets)
 const flags=all.flatMap(([t,v])=>v.issues.map(i=>[t,i.date,fmt(i.nasdaq),fmt(i.yahoo),fmt(i.other),'后两者一致']))
 const files=Object.entries(m.files).sort().map(([key,a])=>[link(a.url,key),dateCN(a.received),'<code title="'+a.sha256+'">'+a.sha256.slice(0,16)+'…</code>'])
 $('checks').innerHTML='<section class="card"><div class="split"><h2>行情核验范围</h2>'+badge(state.valid?'当前快照通过':'仅历史回看',state.valid)+'</div><p>批次 <code>'+esc(r.id)+'</code>　北京时间 '+dateCN(m.finished)+'　最近已收盘交易日 '+state.expected+'</p><p>逐日检查美股交易日、价格、成交量有效性、缺失、重复和复权变化。Nasdaq 与 Yahoo 的最新收盘须相差不超过 0.011 美元。历史价差超过 0.1% 或 Nasdaq 量缺失，须由 Stock Analysis 与 Yahoo 复核，否则整批暂停。不同网站可能共用上游。摘要能发现本地内容变化，不能证明源头无误。</p>'+
 table(['标的','交易日数','Yahoo USD','Nasdaq USD','最大价差','第三方天数','SEC 文件'],all.map(([t,v])=>[t,v.days,fmt(v.close),fmt(v.nasdaq),fmt(v.gap*100,3)+'%',v.checked,v.filing?link(v.filing.url,v.filing.filed):t==='SPY'?'不适用':'未采用']))+
 '<h3>有分歧的历史记录 · '+flags.length+' 条</h3>'+table(['标的','美东日期','Nasdaq','Yahoo','Stock Analysis','处理'],flags)+
 '<p class="foot">这里保留争议值，研究使用复权收益，未用争议日的 Nasdaq 值替换。第三来源如未取得，只能在前两者没有异常时继续。SEC 仅显示近期有同一报告可比期的净利润。</p></section>'+
 '<section class="card"><h2>人民币折算</h2><p>'+f.date+' 的 ECB 交叉汇率为每美元 '+fmt(f.rate,4)+' 元，Yahoo 同日为 '+fmt(f.check,4)+' 元，偏差 '+fmt(100*Math.abs(f.check/f.rate-1),2)+'%。报价时点不同，超过 1% 停用。ECB 仅供估值，不能当作银行可成交价。</p><p>样本中 '+f.nonPublicationDays+' 个美股交易日没有当日 ECB 数据，按此前最近一次公布值估值，最多相隔五个自然日。历史汇率仅来自 ECB。</p></section>'+
 '<section class="card"><h2>原始来源与文件摘要</h2><p>链接指向远程来源，可能随时间变化。固定的原始响应位于本地 <code>cache/'+esc(r.id)+'/</code>。时间按北京时间展示。按个人研究用途使用，勿分发原始行情。</p>'+table(['来源','收取时间','SHA-256 前 16 位'],files)+
 (Object.keys(m.errors).length?'<p>未取得的来源 '+esc(Object.keys(m.errors).join('、'))+'</p>':'')+'<p class="foot">研究版本 '+esc(r.version)+' · 代码摘要 <code>'+r.engine+'</code></p></section>'
}
function show(){
 for(const t of ['main','audit','model'])$(t).hidden=!r||tab!==t
 document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab))
 if(r){if(tab==='model')modeling();if(tab==='audit')auditPage();if(tab==='main')stock()}
}
async function load(){
 clearTimeout(slow)
 try{
  const s=await fetch('/api/state').then(x=>x.json())
  stamp=Date.now();state=s;r=s.report
  $('stamp').textContent=s.busy?'抓取与校验中':s.valid?'收盘 '+r.date:'暂停试算'
  $('stamp').className=s.valid?'ok':''
  $('refresh').disabled=s.busy
  if(r&&!$('holds').children.length)$('holds').innerHTML=Object.keys(r.assets).map(t=>'<label>'+t+' · 元<input type="number" min="0" step="0.01" id="h_'+t+'" value="0"></label>').join('')
  show()
  if(!s.valid){
   ++pending;hidePlan('等待有效快照。');notice(s.busy?'正在更新公开数据，通常需要一至两分钟。旧数据仅供回看。':s.error||'暂无有效数据')
  }else{notice();await analyze()}
 }catch(e){++pending;state={valid:false};hidePlan('无法核验本机数据。');notice('读取失败，请检查本地服务。'+e.message);$('stamp').textContent='无法核验';$('stamp').className='';$('refresh').disabled=false}
 slow=setTimeout(load,state?.busy?3500:60000)
}
btns('[data-tab]',b=>{tab=b.dataset.tab;show()})
btns('[data-n]',b=>{period=+b.dataset.n;document.querySelectorAll('[data-n]').forEach(v=>v.classList.toggle('on',v===b));chart()})
$('search').onsubmit=e=>{e.preventDefault();analyze()}
document.querySelector('.controls').oninput=()=>{++pending;clearTimeout(timer);hidePlan('重新计算中');timer=setTimeout(analyze,250)}
$('reset').onclick=()=>{$('budget').value=100000;$('horizon').value='unknown';$('risk').value=0;document.querySelectorAll('#holds input').forEach(b=>b.value=0);analyze()}
$('example').onclick=()=>{$('horizon').value='long';$('risk').value=20;analyze()}
$('refresh').onclick=async()=>{
 $('refresh').disabled=true
 try{const s=await post('update',{});await load();if(!s.started&&!state.busy)notice('距上次请求不足一分钟，请稍后再试。')}
 catch(e){notice(e.message);$('refresh').disabled=false}
}
$('download').onclick=()=>{
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify(state.manifest,null,2)],{type:'application/json'}));a.download=r.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000)
}
window.addEventListener('resize',()=>Object.values(charts).forEach(draw=>draw()))
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-stamp>30000)load()})
load()
