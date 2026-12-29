import {test} from 'node:test'
import assert from 'node:assert/strict'
import {ledger,recovered,reviewPanel,identity} from '../reviews.js'
const now=1800000000
const counts={local_suspected:0,upstream_suspected:0,resolver_suspected:0,ambiguous:0}
const loss={id:'R15/R16',status:'review',evidence:{...counts,ts:now,samples:15,
  gateway_lost:0,gateway_sent:30,internet_lost:1,internet_sent:30}}
const other={id:'R2',status:'failed'}
const data={ts:now,errors:0,health:{ok:true,ts:now},freshness:{history:{status:'ok'},health:{status:'ok'}},
  latest:{ts:now,gateway_ms:4,internet_ms:7,dns_status:'ok',tailscale:true},events:[],
  resilience:{clock:{state:'ok'},freshness:{status:'ok'}},summary:{last_issue_ts:now-720,
  classifications:{...counts,reachable:15},samples:15,loss:{gateway:{sent:30,lost:0},internet:{sent:30,lost:1}}}}
const storage=()=>({text:null,getItem(){return this.text},setItem(k,value){this.text=value}})
const group=(store,attention=[loss,other],d=data,t=now)=>store.group({attention},d,t,false)
test('selective and bulk state changes retain active failures, preserve notes and support undo',()=>{
  const db=storage(),store=ledger(()=>db)
  const active=group(store).attention
  assert.ok(store.update([active[0]],'Investigating','<img src=x>',now))
  assert.equal(group(store).attention[1].review,undefined)
  assert.ok(store.update(group(store).attention,'Resolved',undefined,now))
  assert.equal(group(store).attention[0].id,'R2')
  assert.equal(group(store).reviewed[0].review.comment,'<img src=x>')
  assert.equal(group(ledger(()=>db)).reviewed.length,1)
  assert.ok(store.undo())
  assert.equal(group(store).attention[0].review.state,'Investigating')
  assert.ok(store.update([group(store).attention[0]],'Deferred','',now))
  assert.equal(group(store).reviewed[0].review.comment,'')
  assert.ok(store.update(group(store).reviewed,'Open',undefined,now))
  assert.equal(group(store).attention.length,2)
})
test('growing sample totals refresh the same review, recurrence and new exceptions reopen',()=>{
  const db=storage(),store=ledger(()=>db)
  store.update(group(store).attention,'Deferred','<script>private</script>',now)
  const next=structuredClone(data),row=structuredClone(loss)
  next.ts=next.latest.ts=row.evidence.ts=now+60
  next.summary.samples=next.summary.classifications.reachable=row.evidence.samples=16
  for(const key of ['gateway','internet']) next.summary.loss[key].sent=row.evidence[key+'_sent']=32
  assert.equal(group(store,[row,other],next,now+60).reviewed.length,1)
  assert.notEqual(identity(row,next),identity({...row,evidence:{...row.evidence,internet_lost:2}},next))
  next.summary.last_issue_ts+=120
  assert.equal(group(store,[row],next,now+60).attention[0].review,undefined)
  assert.equal(group(store,[other]).attention[0].review,undefined)
  const past=reviewPanel([],store,new Set(),'Open',(...a)=>a.at(-1))
  assert.ok(past.includes('&lt;script&gt;'))
  assert.ok(!past.includes('<script>'))
})
test('incomplete, stale, failed, expired, recent or ambiguous evidence remains visible',()=>{
  assert.ok(recovered(loss,data,now,false))
  assert.ok(!recovered(loss,data,now,true))
  for(const change of [d=>d.ts-=300,d=>d.errors=1,d=>d.summary.last_issue_ts=now-86400,
    d=>d.summary.last_issue_ts=now-60,d=>d.summary.last_issue_ts=null,d=>d.events.push({kind:'internet'}),
    d=>d.latest.gateway_ms=null,d=>d.latest.dns_status='timeout',d=>d.summary.loss.internet.lost=2,
    d=>d.summary.classifications.ambiguous=1,d=>d.resilience.clock.state='unknown',d=>d.health.ok=false]){
    const d=structuredClone(data)
    change(d)
    assert.equal(recovered(loss,d,now,false),false)
  }
})
test('storage denial, malformed input, competing updates and quota failures fail visibly',()=>{
  for(const db of [{getItem(){throw Error()}},{getItem:()=>'{malformed'},
    {...storage(),setItem(){throw Error()}}, {...storage(),setItem(){}}]){
    const store=ledger(()=>db)
    assert.equal(store.update(group(store).attention,'Resolved','',now),false)
    assert.ok(store.error)
    assert.equal(group(store).attention.length,2)
  }
  const db=storage(),store=ledger(()=>db)
  db.text='[]'
  assert.equal(store.update(group(store).attention,'Resolved','',now),false)
  assert.ok(store.error)
})
test('storage is bounded',()=>{
  const db=storage(),store=ledger(()=>db)
  for(let i=0;i<101;i++) store.update([{key:'test'+i,id:'R1'}],'Open','note',now)
  assert.equal(JSON.parse(db.text).length,96)
  assert.equal(store.update([{key:'K',id:'R1'}],'Resolved','a'.repeat(501),now),false)
})
test('a state chosen during an active or uncertain finding cannot later hide it',()=>{
  const db=storage(),store=ledger(()=>db)
  const active=group(store,[loss],{...data,errors:1}).attention
  assert.ok(store.update(active,'Resolved','',now))
  assert.equal(group(store,[loss]).attention.length,1)
  assert.equal(group(store,[loss]).reviewed.length,0)
})
