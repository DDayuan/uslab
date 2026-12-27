const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const html=fs.readFileSync(path.join(__dirname,'../factorlab/output/20261216T002545-retry/index.html'),'utf8')
const data=html.match(/<script type="application\/json" id="data">(.+?)<\/script>/s)[1]
const d=JSON.parse(data), elements=new Map()
function get(id){
  assert.ok(html.includes('id="'+id+'"'))
  if(!elements.has(id)) elements.set(id,{value:'',innerHTML:'',textContent:''})
  return elements.get(id)
}
get("data").textContent=data
get("h").value=get("mh").value="6"
vm.runInNewContext(html.split("<script>")[1].split("</script>")[0],{document:{getElementById:get}})
assert.match(get("coverage").textContent,/GOOGL.*未纳入/)
assert.match(get("window").textContent,/18 个滚动起点，最多 3/)
assert.match(get("readout").textContent,/-0.010/)
assert.equal(d.factors.length,64)
for(const a of d.factors){
  get("h").value=String(a.months)
  get("name").value=a.factor
  get("name").onchange()
  assert.equal(get("groups").innerHTML.split("<i style").length,6)
  assert.ok(get("formula").textContent.includes(a.formula))
  assert.ok(!/NaN|undefined|Infinity/.test(get("groups").innerHTML+get("ic").innerHTML))
}
for(const ticker of Object.keys(d.stocks)){
  get("stock").value=ticker
  get("stock").onchange()
  assert.ok(get("coverage").textContent.includes(ticker))
}
get("mh").value="1"
get("mh").onchange()
assert.match(get("window").textContent,/23 个滚动起点/)
assert.equal(get("models").innerHTML.split("<tr>").length,8)
assert.doesNotMatch(html,/fetch\(|XMLHttpRequest|<script src=|<iframe /)
console.log("R2 OK · 64 factor/period pairs, 7 models, 25 coverage checks")
