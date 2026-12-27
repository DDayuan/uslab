// Owner-private dispatch enforces authentication. Published data is never a trading instruction.
const json=(x,status=200)=>Response.json(x,{status,headers:{"cache-control":"no-store"}})
const hex=async text=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text))),b=>b.toString(16).padStart(2,"0")).join("")
const original=JSON.parse(initial)
const equalKeys=(x,y)=>Object.keys(x).sort().join("|")===Object.keys(y).sort().join("|")
const iso=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)
const hash=x=>/^[0-9a-f]{64}$/.test(x)
function validate(d) {
 if(!equalKeys(d,original)||d.version!=="F2"||d.digest!==original.digest||d.rows.length!==original.rows.length||
    !iso(d.day)||d.day>new Date().toISOString().slice(0,10)||JSON.stringify(d.goal)!==JSON.stringify(original.goal))return false
 if(!/^\d{8}T\d{6,12}$/.test(d.consensus)||!/^\d{8}T\d{6}(?:-[a-z0-9]+)?$/.test(d.id)||!Number.isFinite(Date.parse(d.asOf))||!Number.isFinite(Date.parse(d.expires)))return false
 for (const [i,r] of d.rows.entries()){
   const base=original.rows[i],c=r.cons, [one,two,three]=r.years
   if(!equalKeys(r,base)||r.t!==base.t||!Number.isFinite(r.quote)||r.quote<=0||r.years.length!==3||
     JSON.stringify(r.guide)!==JSON.stringify(base.guide)||JSON.stringify(r.decisions)!==JSON.stringify(base.decisions)||
     Object.values(r.decisions).some(v=>v!==null)||!equalKeys(c,base.cons)||
     !iso(c.date)||c.date>d.day||!iso(r.actual.sharesDate)||r.actual.sharesDate>d.day||!hash(c.sha256))return false
   if(![c.url,r.guide.url,r.actual.url,...Object.values(r.sources).map(s=>s.url)].every(u=>/^https:\/\//.test(u)))return false
   if(!r.sources.yahoo||!r.sources.sec||(!r.sources.nasdaq&&!r.sources.check)||c.url!==base.cons.url)return false
   if(c.sha256===base.cons.sha256&&Object.keys(c).some(k=>k!=="received"&&JSON.stringify(c[k])!==JSON.stringify(base.cons[k])))return false
   if(!(c.sales>0)||!(c.next===null||c.next>0)||r.nextGrowth!==(c.next===null?null:c.next/c.sales-1))return false
   if(!r.years.every((p,j)=>equalKeys(p,base.years[j])&&p.fy===c.year+j))return false
   for(const k of ["sales","op","net","fcf","eps"]){
     if(one[k]!==c[k]||three[k]!==null||two[k]!==({sales:c.next,eps:c.nextEps}[k]??null))return false
   }
 }
 return true
}
// R1 is an independent, user-opened evidence appendix. It never modifies F2.
function validStudy(x,cur) {
 const root=JSON.parse(research)
 if(x.version!=="R1"||x.sourceCode!==root.sourceCode||x.id!==cur.id||x.day!==cur.day||
    x.expires!==cur.expires||x.goal!==cur.goal.drawdown||x.rows.length!==cur.rows.length||
    !iso(x.review)||!iso(x.execution)||x.execution<=x.review||x.review<x.day||
    x.curve.at(-1)[0]!==cur.day||x.metrics.whole.top5.end!==cur.day||
    x.months!==x.ledger.length||x.windows.length!==x.months-12)return false
 const names=new Map(cur.rows.map(r=>[r.t,r]))
 const border=x.rows[4].ratio
 const free=x.rows.filter(r=>r.ratio>border).length
 const tied=x.rows.filter(r=>r.ratio===border).length
 const weights=new Map(Object.entries(x.holdings))
 let last=Infinity
 for(const r of x.rows){
  const q=names.get(r.t)
  if(!q||r.name!==q.name||Math.abs(r.close-q.quote)>.0051||r.filed>=cur.day||r.assets<=0||
    r.ratio!==r.cfo/r.assets||r.ratio>last||!iso(r.end)||!iso(r.filed)||
    x.sources[r.t+'.sec.json'].sha256!==q.sources.sec.sha256||
    x.sources[r.t+'.yahoo.json'].sha256!==q.sources.yahoo.sha256)return false
  if(![r.url,r.annualUrl||r.url].every(u=>/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/[0-9/]+[0-9-]+-index\.htm$/.test(u)))return false
  if(r.ratio>=border){
   if(weights.get(r.t)!==(r.ratio>border?1/5:(5-free)/5/tied))return false
   weights.delete(r.t)
  }
  names.delete(r.t)
  last=r.ratio
 }
 return !names.size&&!weights.size
}
const html=page=>new Response(page,{headers:{"content-type":"text/html; charset=utf-8","cache-control":"no-store","referrer-policy":"no-referrer","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"}})
export default {async fetch(req,env){
 // The runtime clock is only available in request scope.
 if(!validate(original))return json({error:"Invalid F2 deployment"},503)
 const path=new URL(req.url).pathname
 const store=env.BUCKET
 const latest=await store.get("latest.json")
 const saved=latest?await latest.text():null
 let raw=initial
 if(saved){try{const record=JSON.parse(saved);if(record.asOf>=original.asOf&&validate(record))raw=saved}catch{}}
 const cur=JSON.parse(raw)
 if(["/study","/study.json","/study-sync"].includes(path)){
   const key="r1/"+cur.id+".json"
   if(req.method==="POST"&&path==="/study-sync"){
     if(req.headers.get('content-type')!=="application/json"||req.headers.get('origin')||!req.headers.has("x-report-sha256"))return json({error:"private client only"},403)
     const body=await req.text()
     if(body.length>800000||await hex(body)!==req.headers.get("x-report-sha256"))return json({error:"digest"},400)
     try{if(!validStudy(JSON.parse(body),cur))throw Error()}catch{return json({error:"R1 batch mismatch"},422)}
     await store.put(key,body)
     return json({id:cur.id,report:await hex(body)})
   }
   if(req.method!=="GET"||path==="/study-sync")return json({error:"unsupported"},405)
   const blob=await store.get(key)
   const body=blob?await blob.text():research
   const study=JSON.parse(body)
   if(!validStudy(study,cur))return new Response("R1 研究等待同日行情和财报核验。请稍后刷新。",{status:503,headers:{"content-type":"text/plain;charset=utf-8","cache-control":"no-store"}})
   if(path==="/study.json")return new Response(body,{headers:{"content-type":"application/json","cache-control":"no-store"}})
   return html(studyTpl.replace("__STUDY__",()=>JSON.stringify(study).replace(/</g,"\\u003c")))
 }
 if(req.method==="GET"&&path==="/runner.zip")return new Response(Uint8Array.from(atob(bundle),c=>c.charCodeAt(0)),{headers:{"content-type":"application/zip","cache-control":"no-store","x-bundle-sha256":bundleSha}})
 if(req.method==="GET"&&path==="/status")return json({version:cur.version,code:cur.digest,day:cur.day,id:cur.id,source:saved===raw?"archive":"initial",report:await hex(raw),bundle:bundleSha,asOf:cur.asOf})
 if(req.method==="GET"&&path==="/report.json")return new Response(raw,{headers:{"content-type":"application/json","cache-control":"no-store"}})
 if(req.method==="POST"&&path==="/sync"){
    if(req.headers.get('content-type')!=="application/json"||req.headers.get('origin')||!req.headers.has("x-report-sha256"))return json({error:"cloud client only"},403)
    const body=await req.text()
    if(body.length>800000||await hex(body)!==req.headers.get("x-report-sha256"))return json({error:"digest"},400)
    let d
    try{d=JSON.parse(body);if(!validate(d))return json({error:"unexpected report"},422)}catch{return json({error:"invalid"},400)}
    if(d.day<cur.day||d.asOf<cur.asOf)return json({error:"stale"},409)
    await store.put("history/"+d.day+"/"+await hex(body)+".json",body)
    await store.put("latest.json",body)
    return json({id:d.id,day:d.day,report:await hex(body)})
 }
 if(req.method!=="GET"||path!=="/")return new Response("Not found",{status:404})
 const page=tpl.replace('<nav class="flex">','<nav class="flex"><a href="/study">五股回测 ↗</a>').replace("__REPORT_JSON__",()=>JSON.stringify(cur).replace(/</g,"\\u003c"))
 return html(page)
}}
