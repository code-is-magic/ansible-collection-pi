import test from 'node:test'
import assert from 'node:assert/strict'
import catalog from '../catalog.json' with {type:'json'}
import {guideLink, cadence, timing, matches, schedules, events} from '../guide.js'
import {normalize, releaseWatcher, staleReasons} from '../data.js'

test('checks and schedules resolve to local hash destinations',()=>{
  for (const id of [...Object.values(events),...Object.values(schedules)]) {
    assert.ok(Object.hasOwn(catalog,id),id)
    assert.ok(guideLink(id,'Check').includes('#guide/'+encodeURIComponent(id)))
  }
  assert.equal(guideLink('absent','<test>'),'&lt;test&gt;')
})
test('topic filters support issue ID, category and multiple words',()=>{
  const entry=['N2',{category:'Network',purpose:'Gateway latency',title:'Connection',dependencies:['P4']}]
  assert.equal(matches(entry,' gAteWAY n2 ','Network'),true)
  assert.equal(matches(entry,'P4',''),true)
  assert.equal(matches(entry,'gateway','System'),false)
  assert.equal(matches(entry,'unrelated',''),false)
})
test('show only live cadence and preserve unknown schedules',()=>{
  assert.equal(cadence(null),'Schedule unavailable')
  assert.equal(cadence('*-*-* *:00/15:00'),'Every 15 minutes')
  assert.equal(cadence('*-*-01 05:00:00'),'First of month · 05:00')
  assert.equal(cadence('Sun *-*-* 04:30:00'),'Sun · 04:30')
  assert.equal(cadence('hourly'),'hourly')
  assert.equal(timing({calendar:'*-*-* 03:15:00',jitter_s:900,catch_up:true}),'Daily · 03:15 · up to 15m delay · catch-up enabled')
})
test('detect active releases without reload loops on missing or invalid metadata',()=>{
  const check=releaseWatcher()
  assert.deepEqual([null, 'a'.repeat(64), '', 'a'.repeat(64), 'b'.repeat(64), 'b'.repeat(64)].map(check),
    [false,false,false,false,true,false])
})
test('clock skew, missing and stale sources stay distinct from current data',()=>{
  const snap=normalize({ts:1500, latest:{ts:1450},health:{ts:1400}})
  assert.deepEqual(staleReasons(snap,1510),[])
  assert.deepEqual(staleReasons(snap,2500),['Snapshot','Readings','Device health'])
  assert.deepEqual(staleReasons(normalize({ts:1500}),1500),['Readings','Device health'])
  assert.deepEqual(staleReasons(snap,1300),['Snapshot','Readings','Device health'])
})
