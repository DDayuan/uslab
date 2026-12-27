const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const html=fs.readFileSync(path.join(__dirname,'../fundamentals/output/index.html'),'utf8')
const body=html.match(/<script id="data" type="application\/json">(.+?)<\/script>/s)[1]
const r=JSON.parse(body),elements=new Map()
function get(id){
 assert.ok(html.includes('id="'+id+'"'),id)
 if(!elements.has(id)) elements.set(id,{value:'',innerHTML:'',textContent:'',children:[],querySelectorAll(){
   return [...this.innerHTML.matchAll(/data-t="([A-Z]+)"/g)].map(x=>({dataset:{t:x[1]}}))
 }})
 return elements.get(id)
}
get('data').textContent=body
get('tabs').children=Array.from({length:4},()=>({classList:{toggle(){}}}))
get('pool').value=get('scope').value='25'
get('period').value='6'
const ctx=vm.createContext({document:{getElementById:get}})
const call=code=>vm.runInContext(code,ctx)
call(html.split('<script>')[1].split('</script>')[0])
const check=()=>{for(const v of elements.values())assert.doesNotMatch(v.innerHTML,/NaN|undefined|Infinity|__RESEARCH__|javascript:/)}
check()
assert.ok(get('context').innerHTML.includes(String(r.coverage.complete)))
assert.equal(r.coverage.keys.length,3)
assert.equal(Object.keys(r.formulas).length,15)
assert.ok(get('yearly').innerHTML.includes((r.models[1].gain*100).toFixed(2)+'%'))
assert.ok(get('yearly').innerHTML.includes((r.models[1].cagr*100).toFixed(2)+'%'))
assert.ok(get('yearly').innerHTML.includes(r.models[1].start))
assert.ok(get('yearly').innerHTML.includes(r.models[1].end))
assert.match(get('detail').innerHTML,/NVDA/)
assert.equal(get('stock').value,'')
for(const tab of get('tabs').children)tab.onclick()
get('scope').value='33'
get('scope').onchange()
assert.equal(get('roster').querySelectorAll().length,33)
for(const x of r.companies){
 call("ticker='"+x.t+"';detail()")
 assert.ok(get('detail').innerHTML.includes(x.t))
 if(x.core){assert.ok(get('detail').innerHTML.includes(x.failure));assert.ok(get('detail').innerHTML.includes(x.cons.url))}
 check()
}
for(const p of ['25','33'])for(const h of ['1','3','6','12']){
 get('period').value=h
 get('pool').value=p
 get('pool').onchange()
 for(const v of Object.values(r.formulas))assert.ok(get('ic').innerHTML.includes(v[1]))
 check()
}
for(let i=0;i<r.models.length;i++){
 get('strategy').value=''+i
 for(const m of ['nav','dd']){
   get('mode').value=m
   get('mode').onchange()
   assert.ok(get('model').innerHTML.includes(r.models[i].label))
   check()
 }
}
const before=call('JSON.stringify(R)')
for(let i=0;i<3;i++){
 get('simulate').value=String(i)
 get('stock').value='100'
 get('usd').value='12345'
 get('stock').oninput()
 const out=get('simulation').innerHTML
 assert.ok(out.includes((r.models[i].dd*100).toFixed(2)+'%'))
 assert.ok(out.includes((r.models[i].gain*100).toFixed(1)+'%'))
 get('stock').value='0'
 get('stock').oninput()
 assert.match(get('simulation').innerHTML,/0\.00%/)
 get('stock').value='101'
 get('stock').oninput()
 assert.match(get('simulation').innerHTML,/请输入/)
}
assert.equal(before,call('JSON.stringify(R)'))
console.log('A UI · 33 companies, 8 IC tables, 10 portfolios, user scenarios OK')
