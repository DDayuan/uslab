const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),vm=require('node:vm')
const html=fs.readFileSync(path.join(__dirname,'../sources_lab/output/index.html'),'utf8')
const data=html.match(/<script id="data" type="application\/json">(.+?)<\/script>/s)[1]
const store=new Map()
function get(id){
 assert.ok(html.includes('id="'+id+'"'))
 if(!store.has(id))store.set(id,{value:'',textContent:'',innerHTML:''})
 return store.get(id)
}
get('data').textContent=data
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],{document:{getElementById:get}})
assert.match(get('ratio').textContent,/89.72/)
assert.match(get('comparison').innerHTML,/88.33/)
assert.equal(get('conflict').innerHTML.split('</tr>').length-2,4)
for(const k of ['gaap','adjusted','sales','op','cfo','capex','fcf']){
 get('metric').value=k
 get('metric').onchange()
 assert.equal(get('annual').innerHTML.split('</tr>').length-2,4)
 assert.doesNotMatch(get('bars').innerHTML,/NaN|undefined|Infinity/)
}
assert.match(get('bars').innerHTML,/-9717/)
for(const t of new Set(JSON.parse(data).trends.map(x=>x.t))){
 get('ticker').value=t
 for(const k of ['0y','+1y']){
  get('term').value=k
  get('term').onchange()
  for(const id of ['trends','dated','ends']){
   assert.ok(get(id).innerHTML.includes('>'+t+'<')||get(id).innerHTML.includes('>'+t+' ↗'))
   assert.doesNotMatch(get(id).innerHTML,/undefined|NaN|Infinity/)
  }
 }
}
console.log('R5 OK · 25 companies, both fiscal labels, 7 Tesla series, conflict flags')
