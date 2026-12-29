import {fmt,numeric,time} from './data.js'

function status(source,now,maxAge,state) {
  if(state==='failed') return state
  if(!numeric(source?.ts)) return 'unknown'
  return now-source.ts>maxAge || source.ts>now+60?'stale':state
}
export function operationChecks(ops,now) {
  const {integrity:i,space:s,voltage:v}=ops || {}
  const row=(id,source,age,state,detail)=>({id,status:status(source,now,age,state),
    runtime:source?`${detail} · Last seen ${time(source.ts,true)}`:'No observation yet'})
  const db=['history','reliability','trends','containers'].map(key=>{
    const value=i?.databases?.[key]
    return [key,['ok','failed','busy'].includes(value)?value:'unknown']
  })
  const recent=v?.incidents_24h
  const jobs=[['speedtest','Speed test'],['trends','Trends'],['restore','Restore check']]
    .filter(([key])=>ops?.[key]?.deferred===true)
    .map(([key,label])=>label+' deferred '+time(ops[key].ts,true))
  const mode=s?.defer===true?'Optional jobs paused':s?.defer===false?'Above reserve':'Decision unavailable'
  const size=n=>numeric(n)?fmt(n/1024**3,2)+' GiB':'—'
  return [
    row('S10',s,900,s?.defer===true?'review':s?.defer===false?'ok':'unknown',
      [mode,size(s?.free_bytes)+' free',size(s?.reserve_bytes)+' reserve',...jobs].join(' · ')),
    row('S04',i,8*86400,db.some(([,x])=>x==='failed')?'failed':db.every(([,x])=>x==='ok')?'ok':'unknown',
      db.map(([key,value])=>key+' '+value).join(' · ')),
    row('S11',v,4500,v?.active===true?'failed':recent>=2?'review':v?.active===false&&numeric(recent)?'ok':'unknown',
      [v?.active===true?'Low voltage observed':v?.active===false?'No active warning':'Active state unknown',
        fmt(recent,0)+' incidents in 24h',fmt(v?.incidents,0)+' across '+fmt(v?.boots,0)+' boots',
        v?.last_incident_ts?'Last incident '+time(v.last_incident_ts,true):'',
        v?.latched?'Flag latched this boot':'',v?.uncertain?'Count uncertain':''].filter(Boolean).join(' · '))]
}
