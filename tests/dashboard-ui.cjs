const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict")
const html=fs.readFileSync(process.argv[2],"utf8")
const els=new Map()
function getElementById(id){
 if(!els.has(id))els.set(id,{value:""})
 return els.get(id)
}
const el=getElementById
el("data").textContent=html.match(/id="data">([\s\S]+?)<\/script>/)[1]
const d=JSON.parse(el("data").textContent)
const context={document:{getElementById},location:{protocol:"http:"}}
vm.runInNewContext(html.split("<script>")[1].split("</script>")[0],context)
function count(){return (el("list").innerHTML.match(/class="stock"/g)||[]).length}
assert.equal(count(),d.rows.length)
el("tabs").onclick({target:{dataset:{id:"book"}}})
assert.equal(count(),d.rows.filter(x=>x.weight>0).length)
el("search").value="nvda"
el("search").oninput()
assert.equal(count(),1)
const td={}
el("list").onclick({target:{closest:()=>({dataset:{t:"NVDA"},classList:{toggle:()=>true},parentNode:{insertRow:()=>({insertCell:()=>td})}})}})
assert.match(td.innerHTML,/旧衡远/)
assert.match(td.innerHTML,/模型基准值/)
assert.match(el("metrics").innerHTML,/前十风险配仓/)
assert.match(el("checks").innerHTML,/ICIR/)
console.log('Dashboard OK')
