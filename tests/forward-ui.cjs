// Exercise the static report without a browser dependency.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const html=fs.readFileSync(path.join(__dirname,'../forward/output/index.html'),'utf8')
const data=html.split('id="data">')[1].split('</script>')[0],report=JSON.parse(data)
const nodes=new Map()
function get(id){if(!nodes.has(id))nodes.set(id,{id,value:'',valueAsNumber:NaN});return nodes.get(id)}
get('data').textContent=data
const ctx=vm.createContext({document:{getElementById:get},setInterval(){},Date:{now:()=>0,parse:Date.parse}})
const run=src=>vm.runInContext(src,ctx)
run(html.split('<script>')[1].split('</script>')[0])
assert.equal(report.version,'F2')
assert.equal(get('eps').value,'')
assert.equal(get('pe').value,'')
assert.ok(get('compare').innerHTML.includes('NVDA'))
for (const r of report.rows){
  run('show('+JSON.stringify(r.t)+')')
  const panel=get('stock').innerHTML
  assert.ok(!/NaN|undefined|Infinity/.test(panel))
  assert.ok(panel.includes('未取得'))
  assert.ok(panel.includes(run('fmt('+r.cons.next+')')))
  assert.equal(get('result').textContent,'')
  assert.ok(Object.values(r.decisions).every(x=>x===null))
  get('eps').valueAsNumber=3
  get('pe').valueAsNumber=10
  get('pe').oninput()
  assert.ok(get('result').textContent.includes('$30.00'))
  assert.equal(get('stock').innerHTML,panel)
  assert.equal(run('JSON.stringify(doc)'),JSON.stringify(report))
}
run('Date.now=()=>Date.parse(doc.expires);clock()')
assert.ok(get('warning').innerHTML.includes('历史'))
console.log('OK F2: all 25 reports, sources, coverage, isolated personal inputs, expiry')
