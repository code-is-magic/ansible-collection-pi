import test from 'node:test'
import assert from 'node:assert/strict'
import {chart,clearCharts,coverage,grid} from '../charts.js'
import {guideResults, filters} from '../guide.js'
import {detail} from '../report.js'

test('chart labels reflect observed span separately from requested period',()=>{
  assert.equal(coverage([]),'No readings')
  assert.equal(coverage([{ts:1}]),'One reading')
  const series = [['Internet',r=>r.value]]
  const html=chart('Latency','ms',[{ts:60,value:8},{ts:10860,value:0}],0,12000,series,180,null,[],24)
  assert.match(html,/3h 0m span · 24h window/)
  assert.match(html,/Internet <b>0<\/b>/)
  assert.match(html,/aria-valuemax="2"/)
  clearCharts()
})
test('grid ticks cover the whole data range at round intervals',()=>{
  for(const n of [0.11,0.4,1.3,14,45,103,8000]){
    const {ceiling,count}=grid(n)
    assert.ok(ceiling>=n)
    assert.ok(count===4 || count===5)
  }
  const {ceiling,count}=grid(14)
  assert.equal(ceiling/count,3)
})
test('guide starts grouped and opens matching topics on search',()=>{
  assert.match(guideResults(),/<details data-fold="topics-Network">/)
  filters.query='R15/R16'
  assert.match(guideResults(),/#guide\/R15%2FR16/)
  assert.doesNotMatch(guideResults(),/<details/)
  filters.query=''
})
test('a running minute job does not imply an unavailable schedule',()=>{
  const row={id:'R7',status:'learning',evidence:{observed:7800,required:77760}}
  const data={timers:[{name:'history',active:true,next:null}]}
  assert.doesNotMatch(detail(row,data),/unavailable/)
  data.timers[0].active=false
  assert.match(detail(row,data),/inactive/)
})
