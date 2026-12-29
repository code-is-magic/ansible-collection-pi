import {escape as esc, fmt, numeric, time, staleReasons} from './data.js'
import {events, schedules, guideLink} from './guide.js'

const timestamp = value => Number.isSafeInteger(value) && value > 0 && value < 1e11
const stamp = ts => time(ts,true) + ':' + String(ts%60).padStart(2,'0')
const key = 'demo-pi.visit.v1'

// Keep the previous visit fixed for the current document, including a dashboard
// release reload. Do not read the local high-water mark as this visit's baseline.
export function beginVisit(storage = window, resume = false) {
  let baseline = null, disabled = false
  try {
    const reload = !resume && storage.performance.getEntriesByType('navigation')[0]?.type==='reload'
    const saved = reload ? storage.sessionStorage.getItem(key) : null
    const prior = Number(saved ?? storage.localStorage.getItem(key))
    if (timestamp(prior)) baseline = prior
    storage.sessionStorage.setItem(key,String(baseline || 0))
  } catch {
    disabled = true
  }
  return {
    baseline,
    get disabled(){return disabled},
    record(data,visible,now) {
      if (disabled || !visible || !timestamp(data.ts) || data.errors || staleReasons(data,now).length ||
          !data.coverage || !Array.isArray(data.completed) || !Array.isArray(data.deployments)) return
      try {
        const previous = Number(storage.localStorage.getItem(key))
        if (!timestamp(previous) || previous < data.ts || previous > now+60) {
          storage.localStorage.setItem(key,String(data.ts))
        }
      } catch { disabled = true }
    }
  }
}

export function timeline(data, since = 0) {
  const rows=[]
  function add(ts,type,source) {
    if (timestamp(ts) && ts>since && ts<=data.ts) rows.push({ts,type,source})
  }
  for (const event of data.events) {
    add(event.start,'event',event)
    if (event.result==='recovered') add(event.end,'recovery',event)
    if (event.result==='unknown recovery') add(event.end,'uncertain',event)
  }
  for (const job of data.completed || []) add(job.ts,'job',job)
  for (const change of data.deployments || []) add(change.ts,'deployment',change)
  return rows.sort((a,b)=>b.ts-a.ts)
}

export function gaps(data,visit) {
  const messages=[]
  const c=data.coverage || {}
  if (data.errors || !data.coverage || !Array.isArray(data.completed) || !Array.isArray(data.deployments)) {
    messages.push('Some activity sources are unavailable.')
  }
  if (visit.disabled) messages.push('Browser storage is unavailable. Visit comparisons may be incomplete.')
  const since=visit.baseline
  if (since > data.ts) messages.push('The last visit is newer than this snapshot.')
  else if (since) {
    if (!timestamp(c.first_ts) || since<c.first_ts) messages.push('Readings do not cover the whole visit interval.')
    if (since<c.events_since || (c.events_truncated && !c.events_since)) messages.push('Earlier events may be missing.')
    if (!timestamp(c.deployments_since) || since<c.deployments_since) messages.push('Deployment records do not cover the full interval.')
    if (data.events.some(e=>['monitor gap','reboot'].includes(e.kind) && (e.end || data.ts)>since)) {
      messages.push('A reboot or monitoring gap interrupted observation.')
    }
  }
  return messages
}

const kinds = {event:'Event',recovery:'Recovered',uncertain:'Recovery unknown',deployment:'Deployment',job:'Completed'}
const labels = {gateway:'Gateway',internet:'Internet',dns:'DNS',tailscale:'Tailscale',ethernet:'Ethernet',
  'default route':'Default route',reboot:'Reboot','monitor gap':'Monitoring gap'}
const replayKey = event => encodeURIComponent(event.kind)+'/'+event.start
export const replayLink = event => `<a class="more" href="#activity/replay/${replayKey(event)}">Replay →</a>`
const jobTitle = name => String(name || 'Job').replaceAll(/[-_]/g,' ')

function activityRow({type,source:r,ts}) {
  let title, body='', link=''
  if (type==='deployment') {
    const commit=/^[0-9a-f]{12}$/.test(r.commit) ? r.commit : 'Unrecorded'
    title=esc(jobTitle(r.scope))
    body=`<code>${commit}</code> ${(r.issues||[]).map(id=>guideLink(id,id)).join(' · ')}`
  } else if (type==='job') {
    title=guideLink(schedules[r.name],jobTitle(r.name))
    body='Latest recorded success'
  } else {
    title=guideLink(events[r.kind],labels[r.kind] || r.kind)
    body=type==='event' ? esc(r.result==='open'?'Still open':r.result==='recovered'?'Interruption started':r.result)
      : 'Started '+stamp(r.start)
    link=replayLink(r)
  }
  return `<div class="entry"><div><small>${stamp(ts)}</small><span class="event-type ${type}">${kinds[type]}</span></div>
    <div><b>${title}</b><span class="detail">${body}</span></div>${link}</div>`
}

export function digest(data,visit) {
  const rows=timeline(data,visit.baseline<=data.ts?visit.baseline:0)
  const count = type => rows.filter(row=>row.type===type || (type==='event' && row.type==='uncertain')).length
  const items=[['event','event','events'],['recovery','recovery','recoveries'],['job','job','jobs'],['deployment','deployment','deployments']]
  const summary=items.map(([key,single,plural])=>`<span><b>${count(key)}</b> ${count(key)===1?single:plural}</span>`).join('')
  const since=visit.baseline && visit.baseline<=data.ts
  return `<a class="panel digest" href="#activity"><strong>${since?'Since your last visit':'Recent activity'}</strong>
    ${since?summary:'<span>View events, completed jobs and deployments</span>'}
    <span class="more">${gaps(data,visit).length?'Partial history · ':''}View →</span></a>`
}

export function replayWindow(event) {
  const rows = Array(31).fill(null)
  for (const row of event.replay || []) {
    if (!Array.isArray(row) || !timestamp(row[0])) continue
    const offset = row[0]-event.start
    if (Math.abs(offset)>900) continue
    const index = 15+Math.round(offset/60)
    const target = event.start+60*(index-15)
    if (!rows[index] || Math.abs(row[0]-target)<Math.abs(rows[index][0]-target)) rows[index]=row
  }
  return rows
}

const metric = (label,n,unit) => `<div>${label}<strong>${numeric(n)?fmt(n,2)+' '+unit:'Unavailable'}</strong></div>`
export function reading(row,ts,now) {
  if (!row) return `<p class="empty">${stamp(ts)} · ${ts>now?'Not observed yet':'No reading for this minute'}</p>`
  const [actual,gateway,internet,dns,state,cpu,kib]=row
  return `<p>Observed ${stamp(actual)}</p><div class="measurements">
    ${metric('Gateway',gateway,'ms')}${metric('Internet',internet,'ms')}
    ${state==='ok'?metric('Control DNS',dns,'ms'):`<div>Control DNS<strong>${state==='timeout'?'Timeout':state==='error'?'Failed':'Unavailable'}</strong></div>`}
    ${metric('CPU load',cpu,'%')}${metric('Available RAM',numeric(kib)?kib/1024:null,'MiB')}</div>`
}

let selectedEvent, selectedIndex=15
export function scrub(data,index) {
  const event=data.events.find(e=>replayKey(e)===selectedEvent)
  if (!event) return
  selectedIndex=index
  const ts=event.start+60*(index-15)
  const text=reading(replayWindow(event)[index],ts,data.ts)
  document.querySelector('#readout').innerHTML=text
  document.querySelector('#minute').setAttribute('aria-valuetext',stamp(ts))
  document.querySelectorAll('.minute-band i').forEach((el,i)=>el.classList.toggle('at',i===index))
}
export function marker(row) {
  if (!row) return 'gap'
  return row[4]==='timeout' || row[4]==='error' || row[1]==null || row[2]==null ? 'limited' : 'seen'
}
function replay(data,key) {
  const event=data.events.find(e=>replayKey(e)===key)
  const back='<a class="backlink" href="#activity/events">← All events</a>'
  if (!event) return back+'<p>This event is outside the available history.</p>'
  if (key!==selectedEvent) selectedIndex=15
  selectedEvent=key
  const rows=replayWindow(event)
  const valid=rows.filter(Boolean).length
  const nearby=timeline(data).filter(r=>r.type==='deployment' && Math.abs(r.ts-event.start)<=900)
  const ts=event.start+(selectedIndex-15)*60
  return `${back}<section class="panel replay"><div class="row"><h2>${esc(labels[event.kind]||event.kind)} · ${stamp(event.start)}</h2>${guideLink('F03','Replay guide')}</div>
    <p>${esc(event.result)}${timestamp(event.end)?' · End '+stamp(event.end):''}</p>
    ${valid ? `<div class="minute-band" aria-hidden="true">${rows.map((r,i)=>`<i class="${marker(r)} ${i===selectedIndex?'at':''}"></i>`).join('')}</div>
    <input aria-label="Replay minute" id="minute" type="range" min="0" max="30" step="1" value="${selectedIndex}" aria-valuetext="${stamp(ts)}">
    <div class="bounds"><span>−15 min</span><button id="centre">Event start</button><span>+15 min</span></div>
    <div id="readout" aria-live="polite">${reading(rows[selectedIndex],ts,data.ts)}</div>
    <p class="note">${valid} of 31 minutes observed. Short amber bars mark a missing probe reply or DNS failure. Hatching marks missing or future minutes. Each slot uses its nearest reading within 30 seconds.</p>`
    : '<p class="empty">No minute readings available for this event. Replay covers recent starts only.</p>'}</section>
    <section class="panel"><h2>Deployments within 15 minutes</h2>${nearby.map(activityRow).join('')||'<p class="note">None in the available deployment history.</p>'}</section>`
}

export function activity(data,visit,hash=globalThis.location?.hash || '') {
  const view=hash.split('/')[1]
  if (view==='replay') return replay(data,hash.split('/').slice(2).join('/'))
  const modes={recent:'Since visit',events:'Events',jobs:'Jobs',deployments:'Deployments'}
  const mode=Object.hasOwn(modes,view)?view:'recent'
  const since=mode==='recent' && visit.baseline && visit.baseline<=data.ts ? visit.baseline:0
  const rows=timeline(data,since).filter(r=>mode==='recent' || (mode==='events'
    ? !['deployment','job'].includes(r.type):r.type+'s'===mode))
  const intro=mode==='recent'?(since?'After '+stamp(since):'No previous visit available. Showing recent activity.'):modes[mode]
  const message=mode==='deployments'?'Successful deployments only. Timing alone cannot explain a fault.':
    mode==='events'?'Select Replay to inspect readings around a recorded start.':
    'Only the latest successful completion per job is available. A timer trigger alone is not a completion.'
  return `<div class="sections">${Object.entries(modes).map(([key,label])=>`<a href="#activity/${key}" aria-current="${mode===key?'page':'false'}">${label}</a>`).join('')}</div>
    <section class="panel feed"><div class="row"><h2>${intro}</h2>${guideLink(mode==='deployments'?'F02':mode==='events'?'F03':'F01','Guide')}</div>
      <p class="note">${message}</p>
      ${mode==='recent'?gaps(data,visit).map(text=>`<p class="limit">${text}</p>`).join(''):''}
      ${rows.map(activityRow).join('')||'<p class="empty">No matching records in the available history.</p>'}
    </section>`
}
