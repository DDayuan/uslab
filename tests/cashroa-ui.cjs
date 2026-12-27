const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path')
const content=fs.readFileSync(path.join(__dirname,'../hosted/study.html'),'utf8')
const data=fs.readFileSync(path.join(__dirname,'../hosted/study.json'),'utf8'),d=JSON.parse(data)
const list=new Map()
function get(id){if(!list.has(id))list.set(id,{id,value:''});return list.get(id)}
get('study').textContent=data
const ctx=vm.createContext({document:{getElementById:get},location:{protocol:'https:'},setInterval(){},Date:{now:()=>0,parse:Date.parse}})
const run=code=>vm.runInContext(code,ctx)
run(content.split('<script>')[1].split('</script>')[0])
assert.ok(get('curve').innerHTML.includes('polyline'))
assert.ok(get('pool').innerHTML.includes('NVDA'))
get('cash').value='14928.50'
get('cash').oninput()
assert.ok(get('money').textContent.includes('$2,985.70'))
if(d.day==='2026-12-15'){
 assert.ok(get('money').textContent.includes('$2,031.95'))
 assert.ok(get('stats').innerHTML.includes('18.16%'))
 assert.ok(get('timing').innerHTML.includes('27 次'))
}
run("period('whole');chart('')")
for(const obj of list.values())assert.ok(!/NaN|undefined|Infinity/.test(obj.innerHTML||''))
run('Date.now=()=>Date.parse(d.expires);validity()')
assert.equal(get('cash').disabled,true)
assert.ok(!get('money').textContent.includes('$'))
console.log('OK: R1 holdings, chart, fractional and whole shares, periods and expiry')
