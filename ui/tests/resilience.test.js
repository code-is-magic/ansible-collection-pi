import {displayRenderer} from '../display.js'
import test from 'node:test'
import assert from 'node:assert/strict'
import {runtimeChecks, runtimeWarning} from '../resilience.js'
import {normalize} from '../data.js'
import {diagnosticSummary} from '../diagnostics.js'

const now=1800000000
const good={ts:now,freshness:{status:'ok'},storage:{state:'ok',read_only:false},
  clock:{state:'ok',synced:true},updates:{state:'ok',index_ts:now-1000,install_ts:now-2000}}

test('missing or stale observations cannot pass',()=>{
  for(const raw of [null,{}, {...good,ts:now-181},{...good,ts:now+61},{...good,freshness:{status:'missing'}}]){
    assert.ok(runtimeChecks(raw,now).every(row=>row.status!=='ok'))
  }
  assert.ok(runtimeChecks(good,now).every(row=>row.status==='ok'))
})
test('read-only warning survives stale sample or unavailable history',()=>{
  const raw={...good,ts:now-500,storage:{state:'ok',read_only:true}}
  const data=normalize({ts:now,resilience:raw,errors:['history']})
  assert.match(runtimeWarning(data,false),/Last seen: .*read-only/)
  assert.equal(data.report.find(r=>r.id==='S03').status,'failed')
  assert.match(diagnosticSummary(data,false,now),/Read-only storage observed/)
})
test('clock state and unreliable interval survive recovery, with no raw strings',()=>{
  const clock={synced:true,state:'ok',jump_s:-120,unreliable_from:now-600,unreliable_to:now-480,private:'PRIVATE'}
  const row=runtimeChecks({...good,clock},now)[1]
  assert.equal(row.status,'ok')
  assert.match(row.runtime,/back 120 seconds .*Unreliable interval/)
  assert.doesNotMatch(row.runtime,/PRIVATE/)
  assert.equal(runtimeChecks({...good,clock:{...clock,synced:false}},now)[1].status,'failed')
})
test('active timers and outdated markers cannot override missing or failed delivery',()=>{
  for(const updates of [{state:'ok'}, {...good.updates,index_ts:now-130000},{...good.updates,state:'failed',failed_ts:now-120}]){
    const data=normalize({ts:now,resilience:{...good,updates},timers:[{active:true}]})
    assert.notEqual(data.report.find(r=>r.id==='S09').status,'ok')
  }
})
test('native brand link encloses the icon and name',async()=>{
  const {readFile}=await import('node:fs/promises')
  const html=await readFile(new URL('../index.html',import.meta.url),'utf8')
  assert.match(displayRenderer()(html),/<a class="brand" href="#overview" aria-label="fixture-pi home" rel="home"><img [^>]+><span class="device-name">fixture-pi<\/span><\/a>/)
})
