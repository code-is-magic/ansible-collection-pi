import {broadband,help} from './family.js'
import './family.css'
import './insights.css'
import {comparison,workloads} from './insights.js'
import {impacts} from './impacts.js'
import {runtimeWarning} from './resilience.js'
import './style.css'
import './design.css'
import './activity.css'
import './telemetry.css'
import './appearance.css'
import './reviews.css'
import {ledger,reviewDialog,reviewKey,reviewPanel} from './reviews.js'
import {showDiagnostics} from './diagnostics.js'
import {aggregates,jobHistory,storage,freshness} from './telemetry.js'
import {activity, beginVisit, digest, replayLink, scrub} from './activity.js'
import board from './board.svg'
import {events, filters, guide, guideLink, guideResults, schedules, sourceNames, sources, timing} from './guide.js'
import {releaseWatcher, staleReasons} from './data.js'
import {detail, sections} from './report.js'
import {hint, duration, escape as esc, fmt, normalize, numeric, poll, time, usage} from './data.js'
import {chart, clearCharts, draw} from './charts.js'

const paths = {
  activity:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l4 2',
  guide:'M12 6c-3-2-6-2-10-1v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14',
  overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  network:'M2 12h5l3-8 4 16 3-8h5',
  system:'M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  maintenance:'M15 4a6 6 0 0 0-7 8l-5 5a2.8 2.8 0 0 0 4 4l5-5a6 6 0 0 0 8-7l-4 4-5-5z',
  download:'M12 4v16m-7-7 7 7 7-7', upload:'M12 20V4m-7 7 7-7 7 7',
  refresh:'M20 11a8 8 0 1 0-2 7M20 5v6h-6',
  next:'M9 5l7 7-7 7', clock:'M12 7v5l4 2M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0',
  memory:'M2 6h20v11H2z M6 10v3m4-3v3m4-3v3m4-3v3M5 17v2m5-2v2m5-2v2m4-2v2',
  storage:'M3 14h18v6H3z M3 14l3-9h12l3 9m-6 3h2',
  temperature:'M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 9v8',
  link:'M9 15l6-6M7 10l-2 2a5 5 0 0 0 7 7l2-2M17 14l2-2a5 5 0 0 0-7-7l-2 2'
}
const icon = id => `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${paths[id]}"/></svg>`
const titles = {overview:'Overview', activity:'Activity', network:'Network', system:'System', maintenance:'Maintenance',guide:'Guide'}
const names = {
  S04:'History integrity', S10:'Space reserve', S11:'Power incidents', S03:'Storage mode', S05:'Clock confidence', S09:'Update delivery',
  P4:'Device health', P5:'Local snapshot', R1:'Headscale lookup', R2:'Pending reboot', R3:'Previous shutdown',
  R4:'Failed services', R5:'Boot time', R6:'Configuration drift', R7:'SD card writes', R8:'Disk forecast',
  R9:'Journal limits', R10:'Build cache', R11:'APT cache', R12:'Restore test', R13:'File growth', R14:'Inodes',
  'R15/R16':'Reachability', R19:'Speed baseline', R23:'Local audit', R24:'Containers', R25:'Image versions',
  R26:'VS Code server', R27:'Tool versions', R28:'Daily report'
}
const tone = status => ({learning:'learning',pending:'muted',unavailable:'warn',failed:'bad',error:'bad',ok:'good',review:'warn',stale:'warn',unknown:'muted',skipped:'muted'}[status] || 'muted')
const badge = (status, label = status==='pending'?'Scheduled':status==='ok'?'OK':status) => `<span class="badge ${tone(status)}">${esc(label)}</span>`
const flag = value => value === true ? badge('ok','Up') : value === false ? badge('failed','Down') : badge('unknown')
const quantity = (value, unit, digits=1) => numeric(value) ? `${fmt(value,digits)} <small>${unit}</small>` : '—'
const gib = bytes => numeric(bytes) ? bytes / 1024**3 : null
const mib = kib => numeric(kib) ? kib / 1024 : null
const blank = (msg='No records available') => `<p class="empty">${msg}</p>`
const list = (title, rows, aside='') => `<section class="panel"><div class="row"><h2>${title}</h2>${aside}</div>
  ${rows.length ? rows.map(([key,value]) => `<div class="item"><span>${key}</span><strong>${value}</strong></div>`).join('') : blank()}</section>`
const shortcut = tab => `<a class="more" href="#${tab}">${titles[tab]}${icon('next')}</a>`
const serviceTopics = {
  'ssh.service':'I3','docker.service':'I9','tailscaled.service':'P6','prometheus-node-exporter.service':'P11',
  'demo-proxy.service':'H15e','demo-edge.socket':'H15e','demo-ui-backend.socket':'I19',
  'demo-ui-data.socket':'I19','demo-exporter-backend.socket':'P11','apt-daily-upgrade.timer':'P3'
}
const q = selector => document.querySelector(selector)
const nav = q('nav'), content = q('#content')
let data, fetchedAt, failed = false, hours = 24
const changedRelease = releaseWatcher()
let visit = beginVisit(), hiddenAt = null, reloadPending=false
const tabs = {
  system: {system:'Performance', compare:'Compare', workloads:'Workloads', storage:'Storage', device:'Device', software:'Software', services:'Services'},
  maintenance: {maintenance:'Report', jobs:'Jobs', schedules:'Schedules',timers:'Timers', health:'Health'}
}
const route = ()=>location.hash.slice(1).split('/')
const tab = () => Object.hasOwn(titles,route()[0]) ? route()[0] : 'overview'
function subpage(view) {
  const key=route()[1]
  return Object.hasOwn(tabs[view],key)?key:view
}
function switches(view) {
  if (!tabs[view]) return ''
  return `<div class="sections">${Object.entries(tabs[view]).map(([key,label])=>
    `<a href="#${view}${key===view?'':'/'+key}" aria-current="${subpage(view)===key?'page':'false'}">${label}</a>`).join('')}</div>`
}
const opened=new Set()
const fold = (key,label,count,body)=>`<details data-fold="${key}" ${opened.has(key)?'open':''}>
  <summary id="fold-${key}">${label} <small>${count}</small>${icon('next')}</summary>${body}</details>`
content.addEventListener('toggle',e=>{
  const key=e.target.dataset.fold
  if (!key || !e.target.isConnected) return
  if (e.target.open) opened.add(key)
  else opened.delete(key)
},true)
const range = () => `<div class="range" role="group" aria-label="Chart range">
  <small>Charts</small>${[1,6,24,168,720,2160].map(h=>`<button id="range-${h}" aria-pressed="${hours===h}" data-hours="${h}">${h>24?h/24+'d':h+'h'}</button>`).join('')}</div>`
nav.innerHTML = Object.entries(titles).map(([id,name]) => `<a href="#${id}">${icon(id)}${name}</a>`).join('')
function trend(title, unit, series, fixedMax) {
  const controls = title==='Latency' && tab()==='overview'?range():''
  if (hours>24) {
    const a=aggregates(data,hours)
    if(!a) return `<section class="panel chart"><div class="row"><h2>${title}</h2>${controls}</div>
      <p class="empty">No ${hours/24}-day history available yet.</p>${guideLink('F09','About longer ranges')}</section>`
    return chart(title,unit,a.rows,a.start,a.end,series,a.step*1.1,fixedMax,a.gaps,hours,controls,a.note)
  }
  const spacing = data.history.slice(1).map((r,i) => r.ts-data.history[i].ts).sort((a,b) => a-b)
  const gap = Math.min(720, Math.max(120, (spacing[Math.floor(spacing.length/2)] || 60) * 1.65))
  const start = Math.max(data.ts - hours * 3600, Math.min(data.ts - 600, data.history[0]?.ts ?? 0))
  const windows = data.events.filter(e=>['monitor gap','reboot'].includes(e.kind))
  return chart(title, unit, data.history, start, data.ts, series, gap, fixedMax, windows,hours,controls)
}
function latency() {
  return trend('Latency','ms',[['Internet',r=>r.internet_ms],['Gateway',r=>r.gateway_ms]])
}
function speedCard() {
  const last = data.speed.at(-1)
  const metric = (key, label) => `<div class="speed"><span class="arrow ${key}">${icon(key)}</span><div>
    <span>${label}</span><b>${quantity(last?.[key+'_mbps'], 'Mbps')}</b></div></div>`
  return `<section class="panel speedcard"><div class="row"><h2>${guideLink('I13','Speed test')}</h2>
    ${last && data.ts-last.ts>129600 ? badge('stale') : '<small>Cloudflare</small>'}</div>
    ${last ? metric('download','Download') + metric('upload','Upload') +
      `<div class="stamp">${icon('clock')}${time(last.ts,true)} · ${quantity(last.latency_ms,'ms')}</div>` : blank('Waiting for the first test')}</section>`
}
function vitals() {
  const r = data.latest
  const cells = [
    ['system','CPU load',r.cpu_busy_pct,'%',r.cpu_busy_pct],
    ['temperature','Temperature',r.temperature_c,'°C',null],
    ['memory','Memory used',usage(r.available_kib,data.memory_total_kib),'%',usage(r.available_kib,data.memory_total_kib)],
    ['storage','Storage used',usage(r.free_bytes,data.disk_total_bytes),'%',usage(r.free_bytes,data.disk_total_bytes)]
  ]
  return `<section class="panel vitals"><div class="row"><h2>System vitals <small>${numeric(r.ts) ? '· ' + duration(Math.max(0,Math.floor(Date.now()/1000)-r.ts)) + ' ago' : ''}</small></h2>${tab()==='overview'?shortcut('system'):''}</div><div class="metrics">
    ${cells.map(([id,key,value,unit,progress]) => `<div><span>${icon(id)}${key}</span><b>${quantity(value,unit)}</b>
      ${numeric(progress) ? `<div class="track"><i style="width:${Math.min(100,Math.max(0,progress))}%"></i></div>` : id==='temperature'?'<small>Alert at 80 °C</small>':''}</div>`).join('')}
    </div></section>`
}
const reviews=ledger(), selected=new Set()
let groups, findings=[], bulk='Investigating'
function reviewButton(row) {
  const index=findings.indexOf(row)
  if(index<0||reviews.error) return ''
  const label=names[row.id]||row.id
  return `<div class="review-entry"><button class="review-edit" id="edit-${index}" data-edit="${index}" aria-label="Edit review for ${esc(label)}">${row.review?.state||'Open'} · Edit review</button>
    ${row.review?.comment?'<span class="comment">'+esc(row.review.comment)+'</span>':''}</div>`
}
function reports(rows) {
  return rows.map(r=>{
    const text = detail(r,data,hint(r))
    const {observed,required} = r.evidence || {}
    const progress = r.status==='learning' && numeric(observed) && numeric(required) && required>0
      ? `<progress aria-label="${esc(names[r.id] || r.id)} coverage" max="${required}" value="${Math.min(required,observed)}"></progress>` : ''
    const guideId = r.observation ? 'S06' : r.timer ? schedules[r.id] : r.service ? 'P4' : r.id
    return [`<b>${guideLink(guideId,names[r.id] || r.id)}</b> ${r.service || r.timer || r.observation ? '' : `<small>${esc(r.id)}</small>`}
      ${text ? `<span class="detail">${esc(text)}</span>` : ''}${progress}${reviewButton(r)}`, badge(r.status)]
  })
}
function checkSummary(groups) {
  const learning=groups.upcoming.filter(r=>r.status==='learning').length
  const counts = [['Passing',groups.passing.length,'pass'],['Learning',learning,'learn'],
    ['Scheduled',groups.upcoming.length-learning,'due'],['Attention',groups.attention.length,'action']]
  return `<div class="counts">${counts.map(([title,count,key])=>
    `<a class="${key}" href="#maintenance/${key}"><b>${data.report.length || count?count:'—'}</b>${title}</a>`).join('')}</div>`
}
function deviceStatus(status,sub,uncertain) {
  const {attention,reviewed}=groups
  const title = failed?'Refresh failed':attention.length ? `${attention.length} ${attention.length===1?'item needs':'items need'} attention`
    : uncertain || !data.report.length ? 'Check device status' : reviewed.length?'Recovered issue reviewed':'No action needed'
  const next = data.timers.filter(t=>t.active && t.next>data.ts && !['history','health','containers'].includes(t.name))
    .sort((a,b)=>a.next-b.next)[0]
  const last=data.freshness.snapshot
  return `<section class="device">
    <div class="board"><img src="${board}" alt=""></div>
    <div class="identity"><div>Raspberry Pi 4 ${status}</div>
      <h1>${title}</h1>${sub}</div>
    <div class="checks">${checkSummary(groups)}<a class="summary-link" href="#maintenance">Full report ${icon('next')}</a></div>
    </section>
    ${impacts(data)}
    ${reviews.error?`<p role="alert" class="review-warning">${reviews.error}</p>`:reviews.undoable?`<div class="review-feedback"><span role="status">${reviews.notice}</span><button id="review-undo">Undo</button></div>`:''}
    ${reviewed.length?'<a class="backlink" href="#maintenance/action">Reviewed exception · See evidence →</a>':''}
    ${attention.length?list('Needs attention',reports(attention.slice(0,3)),shortcut('maintenance')):''}
    <div class="timing"><a href="#guide/P5">${icon('storage')} Last snapshot <b>${last?.ts ? time(last.ts,true):'Unavailable'}</b></a>
    <a href="#maintenance/schedules">${icon('clock')} ${next?'Next '+esc(next.name.replaceAll('-',' ')):'Next job'} <b>${next?time(next.next,true):'Unavailable'}</b></a>
    <a class="family-link" href="#overview/help">Help at home ${icon('next')}</a>
    <a href="#guide">${icon('guide')} Device guide ${icon('next')}</a></div>`
}
function overview() {
  return `${digest(data,visit)}<div class="split">${latency()}${speedCard()}</div>${vitals()}${networkCard()}`
}
function networkCard() {
  const s = data.summary
  return `<div class="network-summary">${list('Network · 24h',[
    ['Internet loss',quantity(s.loss?.internet?.pct,'%',2)],
    ['Gateway loss',quantity(s.loss?.gateway?.pct,'%',2)],
    ['Internet p95',quantity(s.latency?.internet?.p95_ms,'ms')],
    ['Gateway p95',quantity(s.latency?.gateway?.p95_ms,'ms')]
  ],tab()==='overview'?shortcut('network'):'')}</div>`
}
function network() {
  const traffic = dir => r => hours>24?r[dir]:r.interface === 'wlan0' ? r['wlan_'+dir+'_kbps'] : r.interface === 'eth0' ? r['eth_'+dir+'_kbps'] : null
  const s = data.summary
  const pct = ['internet','gateway'].map(key=>{
    const t = s.latency?.[key]
    return [`${key === 'internet'?'Internet':'Gateway'} · ${fmt(t?.count,0)} replies`,
      `${fmt(t?.p50_ms)} / ${fmt(t?.p95_ms)} / ${fmt(t?.p99_ms)} ms`]
  })
  const stats = Object.entries(s.samples === 0 ? {} : s.classifications || {}).map(([key,n])=>[esc(key.replaceAll('_',' ')),fmt(n,0)])
  return `<a class="family-link" href="#network/report">Broadband report ${icon('next')}</a><div class="split">${latency()}${networkCard()}</div>
    <div class="pair">${trend('DNS resolution','ms',[['Control',r=>hours>24||r.dns_status==='ok'?r.dns_ms:null],['Headscale OS',r=>hours>24||r.headscale_dns_status==='ok'?r.headscale_dns_ms:null]])}
    ${trend('Device traffic','kbps',[['Received',traffic('rx')],['Sent',traffic('tx')]])}</div>
    <p class="note">DNS shows successful lookups only. Headscale OS lookup failures over 24h: ${fmt(s.lookup_failures,0)}. ${data.latest.headscale_hosts_override?'Local override active. ':''}${guideLink('R1','How DNS works')}</p>
    <div class="pair">${list('Latency · 24h',pct,'<small>p50 / p95 / p99</small>')}
    ${list('Observations · 24h',stats)}</div>
    <div class="split">${list('Recent speed tests',data.speed.slice(-7).reverse().map(r=>[time(r.ts,true),
      `${fmt(r.download_mbps)} ↓ / ${fmt(r.upload_mbps)} ↑ Mbps`]),'<small>Daily</small>')}${speedCard()}</div>
    ${data.events.length?list('Network events',data.events.map(e=>[`<b>${guideLink(events[e.kind],e.kind)}</b><span class="detail">${time(e.start,true)} → ${e.end ? time(e.end,true):'Ongoing'}</span>`,`<span>${esc(e.result)}</span>${replayLink(e)}`])):'<p class="note">No recorded network events.</p>'}
    <p class="note">Sampled charts leave gaps across reboots and missing intervals. DNS includes retry time. Public p50, p95 and p99 use the primary target. Suspected causes are estimates.</p>`
}
function system() {
  const r = data.latest
  const m = data.client_metrics || {}
  const tools = {os:'OS',kernel:'Kernel',python:'Python',docker:'Docker',tailscale:'Tailscale',node:'Node.js',pnpm:'pnpm',uv:'uv'}
  const toolTopics = {python:'P8',uv:'P8',docker:'I9',tailscale:'P6',node:'R27',pnpm:'R27'}
  const freshness = Object.entries(sourceNames).map(([key,title])=>{
    const row=data.freshness[key]
    const age=row?.ts ? time(row.ts,true) : 'No timestamp'
    const limit=numeric(row?.limit_s) ? ' · Limit '+duration(row.limit_s) : ''
    return [`${guideLink(sources[key],title)}<span class="detail">${age}${limit}</span>`,badge(row?.status || 'missing',row?.status==='ok'?'Current':row?.status||'Missing')]
  })
  const page=subpage('system')
  if (page==='compare') return comparison(data,route()[2],route()[3])
  if (page==='workloads') return workloads(data,route()[2]==='week')
  if (page==='storage') return storage(data,list)
  if (page==='system') return `${vitals()}<div class="pair">${trend('Utilisation','%',[['CPU',r=>r.cpu_busy_pct],['Memory',r=>usage(r.available_kib,data.memory_total_kib)]],100)}
    ${trend('Temperature','°C',[['CPU',r=>r.temperature_c]])}</div>
    <div class="pair">${list('Memory and disk',[
      ['Memory available',quantity(mib(r.available_kib),'MiB',0)],['Swap used',quantity(mib(r.swap_used_kib),'MiB',0)],
      ['Disk free',quantity(gib(r.free_bytes),'GiB')],['Disk capacity',quantity(gib(data.disk_total_bytes),'GiB')],
      ['SD writes · 24h',quantity(data.summary.sd_observed_seconds ? gib(data.summary.sd_written_bytes) : null,'GiB',2)],['Observed time',duration(data.summary.sd_observed_seconds)]
    ])}${list('Device checks',[
      ['Throttle flags',numeric(r.throttle_flags)?'0x'+r.throttle_flags.toString(16):'—'],
      ['Storage errors · last minute',fmt(r.storage_errors,0)],[guideLink('R17','Control DNS'),esc(r.dns_status)],
      [guideLink('R1','Headscale OS lookup'),esc(r.headscale_dns_status)],['Headscale DNS only',esc(r.headscale_resolver_status)],
      ['Local override',r.headscale_hosts_override===true?'Active':r.headscale_hosts_override===false?'Off':'—'],
      ['Tailscale',flag(r.tailscale)]
    ])}</div>
    `
  if (page==='device') return `<div class="runtime">${list('Runtime checks',reports(data.report.filter(row=>row.runtime)))}</div><div class="pair">${list('Data freshness',freshness)}
    ${list('Tailscale counters',[
      ['Received',quantity(gib(m.inbound_bytes_total),'GiB',3)],['Sent',quantity(gib(m.outbound_bytes_total),'GiB',3)],
      ['Received packets',fmt(m.inbound_packets_total,0)],['Sent packets',fmt(m.outbound_packets_total,0)],
      ['Health messages',fmt(m.health_messages,0)],['Collected',time(m.ts,true)]
    ],guideLink('H24','Details'))}</div>
    <p class="note">Counters can reset when the Tailscale client restarts.</p>`
  if (page==='software') return list('Installed software',Object.entries(tools).map(([key,title])=>[guideLink(toolTopics[key],title),esc(data.versions[key] || 'Unavailable')]),shortcut('guide'))
  return `${list('Services',data.services.map(s=>[guideLink(serviceTopics[s.name],s.name),badge(s.active===true?'ok':s.state==='failed'?'failed':'muted',s.state || 'Unknown')]))}<p class="note">Service state is local to the Pi. An active socket can have an idle worker.</p>`
}
function maintenance() {
  const {attention,upcoming,passing,reviewed} = groups
  const backup = data.report.filter(r=>['P5','R12'].includes(r.id))
  const checks = Object.entries(data.health.checks || {}).map(([name,ok])=>[guideLink(serviceTopics[name] || 'P4',name),badge(ok===true?'ok':ok===false?'failed':'unknown')])
  const heading = (label,rows) => `<div class="group"><h3>${label} <small>${rows.length}</small></h3>${reports(rows).map(([body,state],i)=>{
    const row=rows[i],index=findings.indexOf(row)
    const checkbox=index>=0&&!reviews.error?`<label class="review-check"><input type="checkbox" id="pick-${index}" aria-label="Select ${esc(names[row.id]||row.id)}" data-pick="${index}" ${selected.has(row.key)?'checked':''}></label>`:''
    return `<div class="item ${checkbox?'review-row':''}">${checkbox}<span>${body}</span>${state}</div>`
  }).join('')}</div>`
  const page = subpage('maintenance')
  const focus=['learn','due','action','pass'].includes(route()[1]) ? route()[1] : ''
  if(page==='timers') return jobHistory(data,list,badge,fold)
  const summary=checkSummary({attention,upcoming,passing})
  const filter=({learn:'learning',due:'pending'})[focus]
  if (page==='maintenance') {
    const visible=filter ? upcoming.filter(r=>r.status===filter):upcoming
    const clear=!attention.length && data.report.length && !data.errors && !failed && !staleReasons(data,Date.now()/1000).length
    return `${!focus||focus==='action'?impacts(data):''}<section class="panel report"><div class="row"><h2>Full report</h2>
      <small>${data.report.length ? time(data.ts,true) : 'Report unavailable'}</small></div>${summary}
      ${focus?`<a class="backlink" href="#maintenance">← Show all checks</a>`:''}
      ${!focus||focus==='action'?reviewPanel(findings,reviews,selected,bulk,fold):''}
      ${!focus||focus==='action'?attention.length?heading('Needs attention',attention):reviewed.length?'':clear?'<p class="clear">No actionable findings in the report</p>':'<p class="note">Report incomplete</p>':''}
      ${(!focus||focus==='action')&&reviewed.length?heading('Reviewed · recovered',reviewed):''}
      ${!focus||filter?visible.length?heading(filter==='learning'?'Learning':filter?'Scheduled':'Learning and scheduled',visible):filter?blank('No matching checks'):'' : ''}
      ${passing.length ? focus==='pass'?heading('Passing',passing):!focus?fold('passing','Passing checks',passing.length,heading('Passing',passing)):'' : ''}
    </section>`
  }
  if(page==='jobs') return `<div class="pair">
    ${list('Local backups',reports(backup))}
    ${list('Latest maintenance',data.maintenance.map(r=>{
      const reported = data.report.find(row=>row.id===r.id)
      const state = r.ts ? r.status : reported?.status==='pending' ? 'pending' : 'unavailable'
      return [`${guideLink(r.id,names[r.id]||r.id)} <small>${esc(r.id)}</small><span class="detail">${r.ts?time(r.ts,true):'No recorded run'}</span>`,badge(state)]
    }))}
    </div>`
  if(page==='schedules') return list('Schedules',[...data.timers].sort((a,b)=>(a.next??Infinity)-(b.next??Infinity)).map(t=>[`<b>${guideLink(schedules[t.name],t.name==="control-pin"?"Daily pin audit":t.name)}</b><span class="detail">${esc(timing(t))}<br>Last trigger · ${time(t.last,true)}<br>Next · ${time(t.next,true)}</span>`,t.active===true?badge('ok','Active'):t.active===false?badge('failed','Inactive'):badge('unknown')]))
  return list('Health checks', checks, '<small>'+time(data.health.ts,true)+'</small>')
}
function render() {
  const view = tab()
  const focused = document.activeElement
  const helper=view==='overview' && route()[1]==='help'
  const printable=view==='network' && route()[1]==='report'
  const draft=q('#reply')
  const now=Math.floor(Date.now()/1000)
  const back=helper?'<a class="backlink" href="#overview">← Overview</a><h1>Help at home</h1>':'<a class="backlink" href="#network">← Network</a><h1>Broadband report</h1>'
  const hadLinkFocus = focused?.matches('#content a[href]')
  const focusKey = focused?.id
  const caret = focusKey==='search' ? [focused.selectionStart,focused.selectionEnd] : null
  nav.querySelectorAll('a').forEach(a=>a.setAttribute('aria-current',a.hash==='#'+view?'page':'false'))
  document.title = printable?'Home broadband report':titles[view] + ' · @@pi.hostname@@'
  document.body.classList.toggle('printing-report',printable)
  q('#sync').innerHTML = `<span title="Last successful fetch · ${time(fetchedAt,true)}">${data?'Fetched '+time(fetchedAt):failed?'Unavailable':'Connecting…'}</span>
    <button type="button" aria-label="Refresh dashboard" title="Refresh" id="refresh">${icon('refresh')}</button>`
  q('#refresh').onclick = polling.refresh
  const staleList=staleReasons(data,Date.now()/1000)
  const stale=staleList.length>0
  const issues=Object.entries(data?.freshness || {}).filter(([key,row])=>row?.status!=='ok' && !staleList.includes(sourceNames[key]))
    .map(([key,row])=>sourceNames[key]+' ('+(row?.status || 'missing')+')')
  const warnUnits = data?.services.filter(t=>t.state==='failed'||t.state==='inactive') || []
  const timers=data?.job_history
  const problemCount=timers?.jobs.filter(j=>['missed','failed','late'].includes(j.state)).length
  const extra=[['Timer checks',timers,900],['Storage survey',data?.storage,129600],['Trends',data?.trends,7200]]
    .filter(([,source,limit])=>source && freshness(source.ts,data.ts,limit)!=='Current').map(([label])=>label)
  const runtime=data?.report.filter(row=>row.runtime&&row.status!=='ok') || []
  const warnings = [runtimeWarning(data,failed),problemCount && 'Maintenance → Timers: '+problemCount+' late, missed or failed '+(problemCount===1?'job':'jobs')+'.',
    extra.length && 'Check stale or inconsistent timestamps: '+extra.join(', ')+'.',warnUnits.length && 'Check inactive or failed units in System.',failed && (data?'Refresh failed. Last successful fetch '+time(fetchedAt,true)+'.':'Could not load device status. Refresh to retry.'),
    stale && 'Missing or stale: '+staleList.join(', ')+'.',
    issues.length && 'Check System → Device for freshness: '+issues.join(', ')+'.',
    reloadPending && 'Dashboard update ready. Finish editing before leaving this view.',
    data?.errors && 'Some data sources are unavailable.']
  q('#banner').classList.toggle('critical',data?.resilience?.storage?.read_only===true)
  q('#banner').textContent = warnings.filter(Boolean).join(' ')
  clearCharts()
  if(helper || printable && data) {
    content.innerHTML='<div class="family-head">'+back+'</div>'+(helper?help(data,route()[2],now,failed):broadband(data,route()[2],now,failed))
    const next=q('#reply')
    if(next && draft?.dataset.edited) {
      next.value=draft.value
      next.dataset.edited='true'
      next.setSelectionRange(draft.selectionStart,draft.selectionEnd)
    }
    if(focusKey) document.getElementById(focusKey)?.focus({preventScroll:true})
    else if (hadLinkFocus) [...content.querySelectorAll('a')].find(a=>a.hash===focused.hash)?.focus({preventScroll:true})
    return
  }
  if (!data) {
    content.innerHTML = view==='guide'?'<div class="pagehead"><h1>Guide</h1></div>'+guide(null,badge)
      : failed?'<a class="backlink" href="#guide">Open the device guide →</a><a class="family-link" href="#overview/help">Help at home →</a>':'<p class="loading">Loading device status…</p>'
    return
  }
  groups=reviews.group(sections(data),data,now,failed)
  findings=[...groups.attention,...groups.reviewed]
  for(const key of selected) if(!findings.some(r=>r.key===key)) selected.delete(key)
  const r = data.latest
  const online = !runtime.length && !failed && !stale && data.health.ok === true && data.ts - data.health.ts <= 900 && data.latest.tailscale!==false
  const status = failed||stale ? badge('stale','Stale') : online ? badge('ok','Online')
    : runtime.some(row=>row.status==='failed') || data.health.ok === false || data.latest.tailscale===false ? badge('failed','Degraded') : badge('unknown','Unverified')
  const link = r.interface==='wlan0'?'Wi-Fi':r.interface==='eth0'?'Ethernet':esc(r.interface)
  const sub = `<div class="sub">${icon('clock')}Uptime ${duration(data.uptime_s)}<i></i>${icon('link')}${link}<i></i>Tailscale ${r.tailscale===true?'up':r.tailscale===false?'down':'—'}</div>`
  const controls=view==='network'||view==='system'&&subpage(view)==='system'?range():''
  const title=view==='overview'?deviceStatus(status,sub,!online || warnings.some(Boolean) || data.latest.tailscale === false):`
    <div class="pagehead"><div><h1>${view==='guide'?'Device guide':titles[view]} ${status}</h1>${sub}</div>${controls}</div>`
  content.innerHTML = `${title}${switches(view)}${view==='guide'?guide(data,badge):view==='activity'?activity(data,visit):({overview,network,system,maintenance})[view]()}`
  content.querySelectorAll('details[data-fold]').forEach(node=>{node.open=opened.has(node.dataset.fold)})
  if (view==='overview' || view==='maintenance') {
    content.insertAdjacentHTML('beforeend','<div class="support"><button id="diagnostics">Diagnostic summary</button>'+guideLink('F15','What is included?')+'</div>')
  }
  if(q('#review-all')) q('#review-all').indeterminate=selected.size>0&&selected.size<findings.length
  draw()
  if (focusKey) document.getElementById(focusKey)?.focus({preventScroll:true})
  else if (hadLinkFocus) {
    const replacement = [...content.querySelectorAll('a')].find(a=>a.hash===focused.hash && a.textContent===focused.textContent)
    replacement?.focus({preventScroll:true})
  }
  if (caret) q('#search')?.setSelectionRange(...caret)
}
const polling = poll({
  async load(signal) {
    const response = await fetch('/api/status',{signal,cache:'no-store',redirect:'error'})
    if (!response.ok) throw Error('Status unavailable')
    return normalize(await response.json())
  },
  success(value) {
    if (changedRelease(value.release)) reloadPending=true
    // Delay a release reload while there is an unsaved reply on screen.
    if (reloadPending && !q('#reply')?.dataset.edited && !q('.review-dialog')) {
      location.reload()
      return
    }
    data = value
    fetchedAt = Date.now()/1000
    failed = false
    render()
    visit.record(data,!document.hidden,fetchedAt)
  },
  failure() { failed = true; render() }
})
content.addEventListener('input', e=>{
  if (e.target.id==='reply') e.target.dataset.edited='true'
  if (e.target.id==='minute') {
    scrub(data,Number(e.target.value))
    return
  }
  if (e.target.id==='search') filters.query=e.target.value
  else if (e.target.id==='category') filters.category=e.target.value
  else return
  q('#topics').innerHTML=guideResults()
  q('#topics').querySelectorAll('details').forEach(node=>{node.open=opened.has(node.dataset.fold)})
})
window.addEventListener('storage',event=>{
  if(event.key===reviewKey||event.key===null){reviews.sync();selected.clear();render()}
})
content.addEventListener('change',e=>{
  const el=e.target
  if(el.id==='bulk-state') bulk=el.value
  else if(el.id==='review-all'){
    selected.clear()
    if(el.checked) for(const row of findings) selected.add(row.key)
  } else if(el.dataset.pick!==undefined){
    const key=findings[Number(el.dataset.pick)].key
    if(el.checked) selected.add(key)
    else selected.delete(key)
  } else return
  render()
})
content.addEventListener('click', e=>{
  if(e.target.dataset.edit!==undefined) {
    const row=findings[Number(e.target.dataset.edit)]
    return reviewDialog(row,names[row.id]||row.id,(state,comment)=>{
      const current=findings.find(r=>r.key===row.key)
      if(!current || current.review!==row.review) return 'Evidence or review changed. Close and review the latest result.'
      const saved=reviews.update([current],state,comment,Math.floor(Date.now()/1000))
      selected.clear()
      render()
      return saved?'':reviews.error||'Review could not be saved.'
    })
  }
  if(e.target.id==='review-undo') reviews.undo()
  else if(e.target.dataset.remove!==undefined) reviews.remove(reviews.past[Number(e.target.dataset.remove)])
  else if(e.target.id==='bulk-save') reviews.update(findings.filter(r=>selected.has(r.key)),bulk,undefined,Math.floor(Date.now()/1000))
  else return
  selected.clear()
  render()
  q('#review-undo')?.focus({preventScroll:true})
})
content.addEventListener('click', e=>{
  if (e.target.id==='print-report') return window.print()
  if (e.target.id==='select-reply') {
    q('#reply').focus()
    return q('#reply').select()
  }
  if (e.target.id==='reset-reply') {
    const reply=q('#reply')
    delete reply.dataset.edited
    reply.value=reply.defaultValue
    return reply.focus()
  }
  if (e.target.id==='diagnostics') return showDiagnostics(data,failed)
  if (e.target.id==='centre') {
    q('#minute').value=15
    scrub(data,15)
    q('#minute').focus()
    return
  }
  if (e.target.id==='clear-filter') {
    filters.query=filters.category=''
    render()
    q('#search').focus()
    return
  }
  if (!e.target.dataset.hours) return
  hours = Number(e.target.dataset.hours)
  render()
  q('[aria-pressed="true"]').focus({preventScroll:true})
})
// Re-selecting the same fragment does not trigger hashchange.
q('.brand').addEventListener('click',event=>{
  if (location.hash==='#overview' && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    window.scrollTo(0,0)
  }
})
window.addEventListener('hashchange',()=>{
  selected.clear()
  q('.review-dialog')?.close()
  render()
  const heading=q('h1')
  if (heading) { heading.tabIndex=-1; heading.focus({preventScroll:true}) }
  window.scrollTo(0,0)
})
window.addEventListener('resize',draw)
document.addEventListener('visibilitychange',()=>{
  if (document.hidden) hiddenAt = Date.now()
  else {
    if (hiddenAt!==null && Date.now()-hiddenAt>=15*60*1000) visit=beginVisit(window,true)
    hiddenAt=null
    if (data) render()
  }
  polling.visible(!document.hidden)
})
render()
polling.visible(!document.hidden)
