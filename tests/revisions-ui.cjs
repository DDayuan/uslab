const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const html=fs.readFileSync(path.join(__dirname,'../revisions/output/index.html'),'utf8')
const raw=html.match(/<script id="payload" type="application\/json">(.+?)<\/script>/s)[1],d=JSON.parse(raw)
const cache=new Map()
function get(id){
 assert.ok(html.includes('id="'+id+'"'))
 if(!cache.has(id))cache.set(id,{value:"",textContent:"",innerHTML:"",scrollIntoView(){}})
 return cache.get(id)
}
get('payload').textContent=raw
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document:{getElementById:get}})
for(const [i,w] of d.windows.entries()){
 get('period').value=String(i)
 for(const f of ['全部','有变化','未变','待核','NVDA / GOOGL / TSLA']){
   get('filter').value=f
   get('filter').onchange()
   assert.equal(get('table').innerHTML.split('</tr>').length-1,(w.summary[f]?.length??(f==='全部'?25:3))*2)
   assert.doesNotMatch(get('table').innerHTML,/NaN|undefined|Infinity/)
 }
 if(w.day==='2026-12-17'){
  get('table').onclick({target:{dataset:{key:'AMAT'}}})
  assert.match(get('evidence').innerHTML,/同日版本冲突/)
  assert.match(get('evidence').innerHTML,/48.17/)
  assert.match(get('evidence').innerHTML,/48.20B/)
 }
}
console.log('R4 OK · observation dates, fiscal-year filters, evidence and conflict display')
