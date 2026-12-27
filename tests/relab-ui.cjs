const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const doc=fs.readFileSync(path.join(__dirname,'../relab/output/index.html'),'utf8')
const raw=doc.match(/<script type="application\/json" id="contents">(.+?)<\/script>/s)[1]
const data=JSON.parse(raw),db=new Map()
function get(id){
 assert.ok(doc.includes('id="'+id+'"'))
 if(!db.has(id)) db.set(id,{id,value:'',textContent:'',innerHTML:''})
 return db.get(id)
}
get('contents').textContent=raw
vm.runInNewContext(doc.split('<script>')[1].split('</script>')[0],{document:{getElementById:get}})
assert.match(get('metrics').innerHTML,/-0.474/)
assert.match(get('example').textContent,/15.8/)
assert.match(get('cards').innerHTML,/H100/)
for(const s of data.stats){
 get('period').value=s.day
 get('period').onchange()
 assert.equal(get('ranks').innerHTML.split('</tr>').length-1,s.n)
}
for(const k of Object.keys(data.kinds)){
 get('kind').value=k
 for(const t of Object.keys(data.companies)){
  get('ticker').value=t
  get('ticker').onchange()
  assert.doesNotMatch(get('cards').innerHTML+get('viz').innerHTML+get('funds').innerHTML,/undefined|NaN|Infinity/)
 }
}
get('ticker').value='NVDA'
get('kind').value='media'
get('kind').onchange()
assert.match(get('cards').innerHTML,/去重后 2 篇/)
get('asof').value='2024-02-29'
get('asof').onchange()
assert.equal(get('cards').innerHTML,'')
get('kind').value='supply'
get('kind').onchange()
assert.match(get('cards').innerHTML,/nvda-20240128/)
assert.doesNotMatch(get('cards').innerHTML,/nvda-20260125/)
console.log('R3 OK · all 18 months, 25 companies and 6 types, dates and provenance')
