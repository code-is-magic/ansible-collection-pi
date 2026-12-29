import test from 'node:test'
import assert from 'node:assert/strict'
import {detail, sections} from '../report.js'

const data={ts:100,health:{},latest:{headscale_dns_status:'ok',dns_status:'ok',headscale_resolver_status:'timeout',
  headscale_hosts_override:true},summary:{lookup_failures:5,last_lookup_failure_ts:50},
  timers:[{name:'docker-cache',active:true,next:101}],report:[]}
test('only measured exceptions count and overlapping symptoms remain identifiable',()=>{
  const report=[{id:'R7',status:'learning'},{id:'R10',status:'pending'},{id:'R8',status:'failed'},
    {id:'R19',status:'ok'},{id:'R1',status:'unavailable'},{id:'R13',status:'unknown'}]
  const group=sections({...data,report})
  assert.deepEqual(group.attention.map(r=>r.id),['R8','R1','R13'])
  assert.equal(group.upcoming.length,2)
  assert.equal(group.passing.length,1)
  assert.ok(sections({...data,report,timers:[]}).attention.some(r=>r.id==='R10'))
})
test('DNS audit and public control are separate from current system lookup',()=>{
  const text=detail({id:'R1',status:'ok',evidence:{pin_status:'ok'}},data)
  assert.match(text,/Headscale lookup passed/)
  assert.match(text,/Public control passed/)
  assert.match(text,/DNS only timed out/)
  assert.match(text,/5 OS lookup failures in 24h, last/)
  assert.match(text,/Override audit verified/)
})
test('network and disk evidence have different windows',()=>{
  const reach=detail({id:'R15/R16',status:'review',evidence:{samples:50,gateway_lost:1,gateway_sent:100}},data)
  assert.match(reach,/Last 24h .*1\/100 gateway probes lost/)
  assert.doesNotMatch(reach,/Daily report/)
  assert.match(detail({id:'R8',status:'learning',evidence:{observed:1,required:3}},data),/1 of 3 daily samples · Daily report/)
  assert.match(detail({id:'R7',status:'learning',evidence:{observed:3600,required:77760}},data),/21h 36m needed/)
  assert.match(detail({id:'R10',status:'pending',evidence:{ts:1,reclaimable_before_bytes:0}},data),/0 GiB reclaimable at check · Dry run .*Next run/)
})
