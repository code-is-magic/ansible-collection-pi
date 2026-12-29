import {time, fmt, duration, numeric, escape as esc} from './data.js'
import {guideLink,schedules} from './guide.js'

export function freshness(ts,now,max) {
  if (!numeric(ts)) return 'Unavailable'
  if (ts>now+60) return 'Clock mismatch'
  return now-ts>max?'Stale':'Current'
}

export function aggregates(data,hours) {
  const trend=data.trends
  const group=trend?.ranges?.[hours/24]
  if (!group?.rows?.length) return null
  const rows=group.rows.map(([ts,count,gap,gateway,internet,dns,headscale,rx,tx,cpu,available,temp])=>{
    const row={ts,count,gap,expected:group.step/60}
    if (!count) return row
    return {...row,gateway_ms:gateway,internet_ms:internet,dns_ms:dns,headscale_dns_ms:headscale,
      rx,tx,cpu_busy_pct:cpu,available_kib:available,temperature_c:temp}
  })
  const count=rows.reduce((n,row)=>n+row.count,0)
  const occupied=rows.filter(r=>r.count>0).length
  const gaps=rows.filter(r=>r.gap || !r.count).map(row=>({start:row.ts-group.step/2,end:row.ts+group.step/2}))
  const status=freshness(trend.ts,data.ts,7200)
  const note=[hours/24+'d · '+duration(group.step)+' means',
    fmt(count,0)+' of ~'+fmt(hours*60,0)+' readings',occupied+'/'+rows.length+' intervals populated',
    'Through '+time(trend.end,true),trend.backfill?'Backfill in progress':'',status==='Current'?'':status].filter(Boolean).join(' · ')
  return {rows,gaps,note,start:trend.end-hours*3600,end:trend.end,step:group.step}
}

const size = bytes => {
  if (!numeric(bytes)) return 'Unavailable'
  if (bytes===0) return '0 B'
  const unit=Math.min(3,Math.floor(Math.log(bytes)/Math.log(1024)))
  return fmt(bytes/1024**unit,2)+' '+['B','KiB','MiB','GiB'][unit]
}
export function storage(data,list) {
  const s=data.storage
  if (!s) return '<p class="panel">No storage survey yet. '+guideLink('F13','Storage guide')+'</p>'
  const buckets=[['snapshots','Local snapshots'],['releases','Dashboard releases'],['packages','APT indexes and cache'],['history','Local history'],['other','Other, including Docker']]
  const entries=buckets.map(([key,title])=>[title,size(s[key+'_bytes'])])
  return `<div class="pair">${list('Root storage',[[`<b>Total used</b>`,size(s.root_used_bytes)],...entries],guideLink('F13','Guide'))}
    <section class="panel survey"><h2>Docker images</h2><b>${size(s.images_bytes)}</b>
    <p>Docker counts shared image layers once. Image storage overlaps \u201cOther\u201d and is excluded from the breakdown total.</p>
    <p class="note">${freshness(s.ts,data.ts,129600)} · Survey ${time(s.ts,true)}</p></section></div>`
}

const states={deferred:'review',ok:'ok',missed:'failed',failed:'failed',late:'review',unknown:'unknown',pending:'pending',catch_up:'learning',disabled:'review',running:'learning'}
function jobBadge(state,badge) {
  return Object.hasOwn(states,state)?badge(states[state],state==='catch_up'?'Catch-up':state==='ok'?'OK':state):badge('unknown')
}
export function jobHistory(data,list,badge,fold) {
  const h=data.job_history
  if (!h) return '<p class="panel">No timer observations yet. '+guideLink('S06','Timer guide')+'</p>'
  const current=h.jobs.map(j=>{
    const times=[['Due',j.due],['Triggered',j.trigger],['Started',j.start],['Finished',j.finish],['Last success',j.last_success],['Next',j.next]]
    const timing=times.filter(([,ts])=>numeric(ts)).map(([label,ts])=>label+' '+time(ts,true))
    if(j.jitter_s>0)timing.push('Allowed delay '+duration(j.jitter_s))
    if(j.catch_up)timing.push('Catch-up enabled')
    return [`<b>${guideLink(schedules[j.name],j.name)}</b><span class="detail">${timing.join(' · ')||'No timing evidence'}</span>`,jobBadge(j.state,badge)]
  })
  const history=h.events.map(e=>[`${guideLink(schedules[e.name],e.name)}<span class="detail">Due ${time(e.due,true)} · Finished ${time(e.finish,true)}</span>`,jobBadge(e.state,badge)])
  return `<section class="panel"><div class="row"><h2>Timer checks</h2>${guideLink('S06','Guide')}</div>
    <p class="note">${freshness(h.ts,data.ts,900)} · Sampled ${time(h.ts,true)}. A trigger alone does not confirm completion.</p>
    ${fold('timer-events','Recent exceptions',history.length,list('Last 30 days',history))}</section>
    ${list('Latest observed runs',current)}`
}
