// Mock the private object store. This test never sends a request to a real site.
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import assert from 'node:assert/strict'
const root=new URL('../hosted/',import.meta.url)
const read=file=>readFileSync(new URL(file,root),'utf8')
const initial=read('initial.json'),report=JSON.parse(initial)
const source="const bundle='',bundleSha='',initial="+JSON.stringify(initial)+",tpl="+JSON.stringify(read('template.html'))+",research="+JSON.stringify(read('study.json'))+",studyTpl="+JSON.stringify(read('study.html'))+";"+read('worker.mjs')
const NativeDate=Date
globalThis.Date=class extends NativeDate {constructor(){super(0)}}
const worker=(await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'))).default
globalThis.Date=NativeDate
let saved='{"version":"F1","asOf":"3000-01-01"}'
const db=new Map()
const env={BUCKET:{get:async k=>k==='latest.json'?{text:async()=>saved}:db.get(k),put:async(k,v)=>{if(k==='latest.json')saved=v;else db.set(k,{text:async()=>v})}}}
const post=async(edit)=>{
 const payload=structuredClone(report)
 edit(payload,payload.rows.find(x=>x.t==='NVDA'))
 const body=JSON.stringify(payload)
 return (await worker.fetch(new Request('https://local.test/sync',{method:'POST',body,headers:{'Content-Type':'application/json','X-Report-SHA256':createHash('sha256').update(body).digest('hex')}}),env)).status
}
assert.equal((await (await worker.fetch(new Request('https://local.test/status'),env)).json()).version,'F2')
for(const edit of [(d)=>d.version='F1',(d,r)=>r.nextGrowth=.36,(d,r)=>r.decisions.entry=1,(d,r)=>r.allocation=.1,(d,r)=>r.years[2].net=0,(d,r)=>r.years[1].sales=1,(d,r)=>r.cons.targets.average=0,(d)=>d.goal.drawdown=.35]){
 assert.equal(await post(edit),422)
}
assert.equal(await post(()=>{}),200)
assert.equal((await (await worker.fetch(new Request('https://local.test/status'),env)).json()).source,'archive')
console.log('OK: Worker accepts only F2 and rejects stale policy / hidden decisions')
const study=JSON.parse(read('study.json'))
for(const [change,status] of [[x=>x.id='wrong',422],[x=>x.holdings.NVDA=.5,422],[x=>x.rows[0].assets=1,422],[x=>{},200]]){
 const x=structuredClone(study)
 change(x)
 const body=JSON.stringify(x)
 const result=await worker.fetch(new Request('https://local.test/study-sync',{method:'POST',body,headers:{'Content-Type':'application/json','X-Report-SHA256':createHash('sha256').update(body).digest('hex')}}),env)
 assert.equal(result.status,status)
}
const result=await worker.fetch(new Request('https://local.test/study'),env)
assert.equal(result.status,200)
assert.ok((await result.text()).includes(study.sourceCode))
assert.equal(JSON.parse(saved).version,'F2')
console.log('OK: R1 is isolated and requires matching, validated F2 sources')
