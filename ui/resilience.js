// This projection is independent of SQLite and the five-minute health export.
const valid = ts=>Number.isSafeInteger(ts) && ts>0 && ts<1e11
const stamp = ts=>valid(ts)?new Date(ts*1000).toISOString().slice(0,19).replace('T',' ')+' UTC':'unavailable'
const known = state=>['ok','failed','stale'].includes(state)?state:'unknown'

export function runtimeChecks(raw,now) {
  const {ts,freshness,storage={},clock={},updates={}}=raw || {}
  const current=valid(ts) && now-ts<=180 && ts-now<=60 && freshness?.status==='ok'
  const age = !valid(ts)?'Evidence missing':ts-now>60 || freshness?.status==='future'?'Timestamp in future'
    :current?'Sampled':'Last seen, stale'
  const sample=age+(valid(ts)?' '+stamp(ts):'')
  const row=(id,state,reason)=>{
    const status=state==='failed'?state:!current?(valid(ts)?'stale':'unknown'):known(state)
    return {id,status,evidence:{ts:valid(ts)?ts:null},runtime:[reason,sample].join(' · ')}
  }
  const ro=storage.read_only
  const storageRow=row('S03',ro===true?'failed':ro===false?storage.state:'unknown',
    ro===true?'Read-only root filesystem or SD card. Preserve access and check storage before attempting writes.'
      :ro===false?'Root and SD flags allow writes. No write test performed.':'Root and SD flags unavailable.')
  const jump=Number.isSafeInteger(clock.jump_s) && Math.abs(clock.jump_s)>=30
  const clockInfo=[clock.synced===true?'Clock synchronised':clock.synced===false?'Clock not synchronised':'Clock sync unknown']
  if (jump) {
    clockInfo.push(`Clock stepped ${clock.jump_s>0?'forward':'back'} ${Math.abs(clock.jump_s)} seconds`)
    clockInfo.push(`Unreliable interval ${stamp(clock.unreliable_from)} to ${stamp(clock.unreliable_to)}`)
  }
  const clockRow=row('S05',clock.synced===false?'failed':clock.synced===true?clock.state:'unknown',clockInfo.join(' · '))
  const markers=[updates.index_ts,updates.install_ts]
  const updateInfo=['Index refresh '+stamp(updates.index_ts),'Upgrade cycle '+stamp(updates.install_ts)]
  if(valid(updates.failed_ts)) updateInfo.push('Last observed failure '+stamp(updates.failed_ts))
  let updateState=known(updates.state)
  if (updateState==='ok' && !markers.every(t=>valid(t)&&t<=now+60)) updateState='unknown'
  if (updateState==='ok' && markers.some(t=>now-t>36*3600)) updateState='stale'
  updateInfo.push('A successful cycle can have no packages to install.')
  const updateRow=row('S09',updateState,updateInfo.join(' · '))
  return [storageRow,clockRow,updateRow]
}

export function runtimeWarning(data,failed) {
  if (!data) return ''
  const raw=data.resilience
  if (raw?.storage?.read_only===true) {
    return (failed || raw.freshness?.status!=='ok' || data.ts-raw.ts>180?'Last seen: ':'')+
      'Root filesystem or SD card read-only. Preserve remote access and inspect storage.'
  }
  if (!raw || raw.freshness?.status!=='ok') return 'Runtime checks are missing or stale. See System → Device.'
  if (raw.clock?.state==='failed') return 'Clock unreliable. Review the affected interval in System → Device before trusting timestamps.'
  if (raw.updates?.state==='failed') return 'Update delivery failed. See System → Device for the latest successful cycles.'
  return ''
}
