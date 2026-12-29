import {test} from 'node:test'
import assert from 'node:assert/strict'
import {compare,comparison,workloads} from '../insights.js'
import {impacts} from '../impacts.js'
import {operationChecks} from '../operations.js'

test('sparse data suppresses changes per metric, loss uses packets and measured zero survives',()=>{
  const a={samples:48,temperature_c:0,counts:{temperature_c:48,cpu_busy_pct:47},cpu_busy_pct:5,internet_sent:96,internet_lost:0}
  const b={...a,temperature_c:5,internet_lost:48}
  const rows=compare(a,b,1)
  assert.deepEqual(rows.map(x=>x.delta),[-5,null,null,null,-50,null])
  assert.equal(compare({...a,samples:47},b,1)[0].delta,null)
  assert.equal(compare({...a,internet_sent:95},b,1)[4].delta,null)
  assert.equal(compare({...a,internet_sent:0},b,1)[4].a.value,null)
  const view={ts:18000,comparisons:{end:18000,windows:{1:{current:a,day:b,week:b}}}}
  for(const key of ['day','week']) assert.match(comparison(view,'1',key),/-50 pp/)
  assert.doesNotMatch(comparison({...view,ts:30000},'1','day'),/-50 pp/)
})
test('Docker impact groups proxy and speed, preserving independent SSH faults',()=>{
  const data={services:[{name:'docker.service',state:'failed'}],health:{checks:{'docker.service':false}},report:[]}
  const text=impacts(data)
  assert.match(text,/Proxy.*speed tests.*SSH is independent/)
  assert.equal(text.match(/docker.service/g).length,1)
  assert.doesNotMatch(text,/Shell access/)
  data.health.checks['ssh.service']=false
  assert.match(impacts(data),/Shell access/)
})
test('runtime checks cover deferrals, recurring voltage and database damage even if stale',()=>{
  const ts=1800000
  const rows=operationChecks({space:{ts,defer:true},speedtest:{ts,deferred:true},integrity:{ts:1,databases:{trends:'failed'}},voltage:{ts,active:false,incidents_24h:2}},ts)
  assert.deepEqual(rows.map(r=>r.status),['review','failed','review'])
  assert.match(rows[0].runtime,/Speed test deferred/)
  assert.match(rows[1].runtime,/trends failed/)
  assert.ok(operationChecks(null,ts).every(r=>r.status==='unknown'))
})
test('workloads keep labels independent, skip missing buckets and annotate partial hours',()=>{
  const ts=1800000
  const view={ts,workloads:{ts,step:900,groups:{proxy:[[ts,2,0]],files:[[ts-900,8,6],[ts,null,null]]},
    week:{step:3600,groups:{proxy:[[ts,1,3,2]],files:[[ts,0,0,0]]}}}}
  const text=workloads(view)
  assert.match(text,/Traefik · CPU.*?/s)
  assert.match(text,/CPU <b>2<\/b>/)
  assert.match(text,/Memory <b>0<\/b>/)
  assert.match(text,/Static server · CPU.*?CPU <b>—/s)
  assert.match(workloads(view,true),/1 \/ 168 buckets · 1 partial/)
  assert.match(workloads(view,true),/0 \/ 168 buckets/)
})
