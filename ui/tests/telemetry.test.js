import test from 'node:test'
import assert from 'node:assert/strict'
import {aggregates, freshness, storage, jobHistory} from '../telemetry.js'
import {diagnosticSummary} from '../diagnostics.js'
import {normalize} from '../data.js'

test('diagnostic summary uses only safe measurements, fixed labels and numeric versions',()=>{
  const privateString='private-name 100.91.8.9 /home/fixture .env token=private-value https://private.invalid sudo cat PRIVATE_LOG'
  const data=normalize({ts:1800000000,latest:{ts:1799999900,tailscale:true,interface:privateString},
    health:{ok:false,ts:1799999900,checks:{[privateString]:false}},
    versions:{docker:'26.1.5',python:'100.91.8.9',os:privateString,node:privateString,uv:'1.2.3\nPRIVATE_LOG'},
    report:[{id:'R7',status:'review',message:privateString,evidence:{secret:privateString}},
      {id:privateString,status:privateString}],events:[{kind:privateString}],release:privateString,
    deployments:[{commit:privateString}],summary:{loss:{gateway:{pct:privateString},internet:{pct:0}}}})
  const text=diagnosticSummary(data,true,1800000000)
  assert.match(text,/Write budget — review/)
  assert.match(text,/docker 26.1.5/)
  assert.match(text,/Refresh failed/)
  assert.match(text,/2027-01-15T08:00:00Z/)
  assert.doesNotMatch(text,/private|100\.64|home|token|sudo|env|PRIVATE|https|R7/)
})
test('missing surveys and stale or future reports stay visible',()=>{
  assert.match(storage({}),/No storage survey/)
  assert.match(jobHistory({}),/No timer observations/)
  assert.equal(freshness(1,1000,900),'Stale')
  assert.equal(freshness(2000,1000,900),'Clock mismatch')
  assert.equal(freshness(101,1000,900),'Current')
  assert.equal(aggregates({},168),null)
})
for (const [days,step] of [[7,3600],[30,14400],[90,28800]]) {
  test(days+' day trends preserve actual zero, empty intervals and incomplete coverage',()=>{
    const end=1800000000
    const rows=Array.from({length:days*86400/step},(_,i)=>[end-days*86400+i*step,0,true])
    rows.at(-1).splice(1,2,12,true,0,1,null)
    const data={ts:end+7600,trends:{ts:end,end,backfill:true,ranges:{[days]:{rows,step}}}}
    const result=aggregates(data,days*24)
    assert.ok(result.rows.length<=360)
    assert.equal(result.rows.at(-1).gateway_ms,0)
    assert.equal(result.rows.at(-1).dns_ms,null)
    assert.equal(result.rows[0].gateway_ms,undefined)
    assert.equal(result.gaps.length,rows.length)
    assert.match(result.note,/12 of ~/)
    assert.match(result.note,/Backfill/)
    assert.match(result.note,/Stale/)
  })
}
