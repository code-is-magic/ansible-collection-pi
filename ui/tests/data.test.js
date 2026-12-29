import test from 'node:test'
import assert from 'node:assert/strict'
import {setTimeout as sleep} from 'node:timers/promises'
import {poll, escape, normalize, usage, time, duration} from '../data.js'

test('invalid snapshots and missing data are distinct from measured zero',()=>{
  assert.throws(()=>normalize(null))
  assert.throws(()=>normalize({ts:'bad'}))
  const empty = normalize({ts:10,history:[null,{ts:'old'}]})
  assert.equal(empty.history.length,0)
  assert.equal(usage(null,123),null)
  assert.equal(usage(5,5),0)
  assert.equal(time(null),'—')
  assert.equal(duration(0),'0s')
  assert.equal(duration(86460),'1d 0h')
})
test('times are ordered, untrusted labels are escaped',()=>{
  assert.deepEqual(normalize({ts:10,history:[{ts:4},{ts:1}]}).history,[{ts:1},{ts:4}])
  assert.equal(escape('<svg "x">&'), '&lt;svg &quot;x&quot;&gt;&amp;')
})
test('poll waits until visible, cancels hidden requests, and never overlaps',async()=>{
  let count=0,active=0,max=0,success=0,failures=0
  const p=poll({
    async load(signal) {
      count++
      max=Math.max(++active,max)
      await new Promise(resolve=>signal.addEventListener('abort',resolve,{once:true}))
      active--
    },
    success(){success++},failure(){failures++},timeout:30,delay:1000
  })
  assert.equal(count,0)
  p.visible(true)
  p.refresh()
  p.visible(false)
  p.visible(true)
  await sleep(60)
  p.visible(false)
  assert.deepEqual({count,max,success,failures,active},{count:2,max:1,success:0,failures:1,active:0})
})
test('settled requests refresh only while visible', async()=>{
  let count=0
  const p=poll({load:async()=>42, success(value){assert.equal(value,42); count++},failure:assert.fail,delay:5})
  p.visible(true)
  await sleep(25)
  p.visible(false)
  assert.ok(count>=2)
  const stopped=count
  await sleep(20)
  assert.equal(count,stopped)
})
