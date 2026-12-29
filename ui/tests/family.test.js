import test from 'node:test'
import assert from 'node:assert/strict'
import {atTime,broadband,help} from '../family.js'

const ts=1800000000, day=86400
const row={ts,interface:'wlan0',gateway_ms:4,internet_ms:14,dns_status:'ok'}
const data={ts,latest:row,events:[],history:[{...row,ts:ts-900,internet_ms:null},{...row,ts:ts-3600}]}
const reply=text=>text.split('</textarea>')[0].split('aria-describedby="reply-note">')[1]
test('help uses distinct actual readings and the closest available replay minute',()=>{
  assert.match(help(data,'0',ts,false),/could reach/)
  assert.match(help(data,'15',ts,false),/router replied/)
  assert.equal(atTime(data,ts-3600).key,'reached')
  assert.equal(atTime(data,ts-541),null)
  const events=[{replay:[[ts-541,4,14,null,'timeout']]}]
  assert.equal(atTime({...data,events},ts-541).key,'dns')
  assert.equal(atTime({...data,latest:{...row,internet_ms:null,gateway_ms:null}},ts).key,'local')
})
test('no reassuring live reply with stale snapshots, missing evidence, monitoring gaps or clock problems',()=>{
  for(const d of [null,{...data,ts:ts-181},{...data,latest:null},{...data,resilience:{clock:{synced:false}}},
    {...data,events:[{kind:'monitor gap',start:ts-60,end:ts+10}]}]) {
    for(const offset of ['0','60'])assert.match(reply(help(d,offset,ts,false)),/can\u2019t tell/)
  }
  assert.match(reply(help(data,'60',ts,true)),/can\u2019t tell/)
  assert.match(reply(help({...data,latest:{...row,internet_ms:null}},'60',ts,false)),/might have dropped/)
})
test('report keeps private fields out and covers complete hour counts and latest UTC dates',()=>{
  const daily=[0,1,2,8,30].map((age,i)=>({ts:ts-age*day,download_mbps:123+i,upload_mbps:60,latency_ms:3,raw:'private'}))
  const events=[{kind:'internet',start:ts-5,result:'private'},{kind:'tailscale',start:ts-5,result:'private'}]
  const w={start:ts-7*day,end:ts,samples:2,internet_lost:0,internet_sent:4,gateway_sent:0,gateway_lost:0}
  const d={...data,events,broadband:{daily,windows:{7:w}}}
  const text=broadband(d,'7',ts,false)
  assert.doesNotMatch(text,/private|tailscale|demo-pi|126<|127</)
  assert.match(text,/3 of 7 dates/)
  assert.match(text,/No measured packets/)
  assert.match(text,/0 \/ 4 lost/)
  assert.match(text,/Partial coverage/)
  assert.match(text,/Recovery unknown/)
  assert.match(broadband(d,'30',ts,true),/4 of 30 dates/)
  assert.match(broadband(d,'30',ts,true),/Saved readings/)
  assert.match(broadband(data,'7',ts,false),/No packet summary/)
  assert.match(broadband(data,'7',ts,false),/0 of 7 dates/)
})
