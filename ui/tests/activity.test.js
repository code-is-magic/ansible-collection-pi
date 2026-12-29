import test from 'node:test'
import assert from 'node:assert/strict'
import {beginVisit, timeline, gaps, replayWindow, reading, marker, activity} from '../activity.js'
import {normalize} from '../data.js'

const mockStore=()=>{
  const entries=new Map()
  return {getItem:key=>entries.get(key)??null,setItem:(key,value)=>entries.set(key,value)}
}
const browser={performance:{getEntriesByType:()=>[{type:'navigate'}]},localStorage:mockStore(),sessionStorage:mockStore()}
const sample = ts => normalize({ts,latest:{ts},health:{ts},coverage:{first_ts:1,events_since:1,deployments_since:1},completed:[],deployments:[]})

test('visit cutoff is fixed during polling and reload; hidden, failed and incomplete snapshots cannot advance it',()=>{
  const first=beginVisit(browser)
  assert.equal(first.baseline,null)
  first.record(sample(1000),true,1000)
  first.record(sample(1100),true,1100)
  assert.equal(first.baseline,null)
  const second=beginVisit(browser)
  assert.equal(second.baseline,1100)
  second.record(sample(1200),true,1200)
  second.record(sample(1300),false,1300)
  second.record({...sample(1400),errors:1},true,1400)
  second.record({...sample(1500),latest:{}},true,1500)
  const reload={...browser,performance:{getEntriesByType:()=>[{type:'reload'}]}}
  assert.equal(beginVisit(reload).baseline,1100)
  assert.equal(beginVisit(reload,true).baseline,1200)
})
test('restricted browser storage falls back to recent history',()=>{
  assert.equal(beginVisit({get performance(){throw Error('disabled')}}).disabled,true)
})
test('history includes recovery for an older incident, bounds, ordered deployments and completed jobs only',()=>{
  const data={...sample(1500),timers:[{name:'history',last:1499}],events:[
    {start:900,end:1100,result:'recovered'},{start:1000,end:1150,result:'unknown recovery'},
    {start:1300,result:'open'}],deployments:[{ts:1400},{ts:1200}],completed:[{name:'health',ts:1450}]}
  assert.deepEqual(timeline(data,1000).map(r=>r.type),['job','deployment','event','deployment','uncertain','recovery'])
  assert.deepEqual(timeline(data,1000).map(r=>r.ts),[1450,1400,1300,1200,1150,1100])
  assert.equal(gaps(data,{baseline:1000}).length,0)
  data.events.push({kind:'monitor gap',start:1000,end:1100})
  data.coverage={first_ts:1200,events_since:1150,deployments_since:1400}
  assert.equal(gaps(data,{baseline:1000}).length,4)
})
test('replay has 31 distinct slots and separates no data, failed DNS and actual zeros',()=>{
  const rows=replayWindow({start:1000,replay:[[100],[997],[1001,0,1,22,'timeout',0,1024],[1900],[1901]]})
  assert.equal(rows.length,31)
  assert.equal(rows.filter(Boolean).length,3)
  assert.equal(rows[0][0],100)
  assert.equal(rows[30][0],1900)
  assert.equal(rows[15][0],1001)
  assert.equal(marker(rows[15]),'limited')
  assert.equal(marker(rows[16]),'gap')
  assert.match(reading(rows[15]),/Timeout/)
  assert.match(reading(rows[15]),/0 ms/)
  assert.match(reading(null,123,120),/Not observed yet/)
  assert.equal(replayWindow({start:100}).filter(Boolean).length,0)
})
test('render only escaped text and commit IDs and local guide links',()=>{
  const input={...sample(2000),deployments:[{scope:'<i>',commit:'000000000001',issues:['F02'],ts:1300},
    {scope:'a',commit:'https://example.invalid',issues:['F03'],ts:1400}]}
  const page=activity(input,{baseline:0})
  assert.doesNotMatch(page,/https:|<i>/)
  assert.match(page,/#guide\/F02/)
  assert.ok(page.indexOf('#guide/F03')<page.indexOf('#guide/F02'))
})

test('a lone sample remains available without interpolation',()=>{
  const slots=replayWindow({start:1500,replay:[[1500,0,0,0,'ok',0,0]]})
  assert.equal(slots.filter(Boolean).length,1)
  assert.equal(marker(slots[15]),'seen')
  assert.equal(marker(slots[14]),'gap')
})

test('valid deployments show matched local issue links, newest first, independent of visit cutoff',()=>{
  const input={...sample(2000),deployments:[
    {scope:'recovery_lock',commit:'0123456789ab',issues:['S01'],ts:1100},
    {scope:'ui',commit:'abcd01234567',issues:['S02','F01','F02','F03'],ts:1700}
  ]}
  const page=activity(input,{baseline:1500},'#activity/deployments')
  const rows=page.split('<div class="entry">').slice(1)
  assert.equal(rows.length,2)
  assert.match(rows[0],/abcd01234567.*#guide\/S02.*#guide\/F01.*#guide\/F02.*#guide\/F03/)
  assert.match(rows[1],/0123456789ab.*#guide\/S01/)
  assert.doesNotMatch(page,/https?:|github\.com/)
  const visit=activity(input,{baseline:1500},'#activity')
  assert.match(visit,/abcd01234567/)
  assert.doesNotMatch(visit,/0123456789ab/)
})
