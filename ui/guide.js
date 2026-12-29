import catalog from './catalog.json' with {type:'json'}
import {escape as esc, duration, hint, numeric, time} from './data.js'
import {detail} from './report.js'

export const schedules = {
  'control-pin':'R1', health:'P4', history:'N2', reliability:'R28', maintenance:'R23',
  containers:'R24', snapshot:'P5', speedtest:'I13', 'docker-cache':'R10', 'apt-cache':'R11'
}
export const events = {
  reboot:'R3', gateway:'N2', internet:'N2', 'monitor gap':'N2', dns:'R17', tailscale:'P6',
  'default route':'R21', ethernet:'R20'
}
export const sourceNames = {
  history:'Readings',health:'Device health',snapshot:'Local snapshot',report:'Daily report',
  speedtest:'Speed test',maintenance:'Maintenance',client_metrics:'Tailscale counters',control_pin:'Pin audit'
}
export const sources = {
  history:'N2',health:'P4',snapshot:'P5',report:'R28',speedtest:'I13',maintenance:'R23',
  client_metrics:'H24',control_pin:'R1'
}
export function guideLink(id, label) {
  return Object.hasOwn(catalog,id)
    ? `<a class="explain" title="Guide · ${esc(catalog[id].title)}" href="#guide/${encodeURIComponent(id)}">${esc(label)}</a>`
    : esc(label)
}

export function cadence(raw) {
  if (typeof raw !== 'string' || !raw) return 'Schedule unavailable'
  const period = raw.match(/^(?:\*-\*-\* )?\*:(?:00|0)\/(\d+):00$/)
  if (period) return 'Every '+Number(period[1])+' minutes'
  if (raw.endsWith('*:*:00')) return 'Every minute'
  const clock = raw.match(/^(?:(\w{3}) )?(?:\*-\*-(\*|01) )?(\d\d:\d\d):00$/)
  return clock ? (clock[1] || (clock[2]==='01'?'First of month':'Daily'))+' · '+clock[3] : raw
}

export function timing(timer) {
  if (!timer) return 'No timing data'
  return [cadence(timer.calendar),timer.jitter_s>0?'up to '+duration(timer.jitter_s)+' delay':'',
    timer.catch_up===true?'catch-up enabled':timer.catch_up===false?'missed runs skipped':''].filter(Boolean).join(' · ')
}

export function matches(entry, query, category) {
  const [id,item] = entry
  if (category && item.category!==category) return false
  const haystack=[id,item.title,item.category,item.purpose,item.action,item.interpretation,item.timer,
    ...item.dependencies].join(' ').toLowerCase()
  return query.trim().toLowerCase().split(/\s+/).every(word=>haystack.includes(word))
}

const entries = Object.entries(catalog)
export const filters = {query:'',category:''}
function cards(found) {
  return `<div class="topics">${found.map(([id,t])=>`
    <a class="topic" href="#guide/${encodeURIComponent(id)}">
      <small>${esc(t.category)} · ${esc(id)}</small>
      <b>${esc(t.title)} <span aria-hidden="true">→</span></b>
      <span>${esc(t.purpose)}</span>
    </a>`).join('')}</div>`
}

export function guideResults() {
  const found = entries.filter(entry=>matches(entry,filters.query,filters.category))
  const count = `<div class="result-total" role="status">${found.length} of ${entries.length} topics</div>`
  if (!found.length) return count+'<p class="empty">No topics found. Try a shorter term or clear the filters.</p>'
  if (filters.query.trim() || filters.category) return count+cards(found)
  return count + [...new Set(entries.map(([,t])=>t.category))].map(category=>{
    const items = entries.filter(([,t])=>t.category===category)
    const key='topics-'+category
    return `<details data-fold="${esc(key)}"><summary id="${esc(key)}">${esc(category)} <small>${items.length}</small>
      <span class="toggle" aria-hidden="true">+</span></summary>${cards(items)}</details>`
  }).join('')
}

function guideIndex() {
  const categories = [...new Set(entries.map(([,t])=>t.category))].sort()
  return `<section class="panel search-panel">
    <h2>Find a service or check</h2>
    <p>Open a topic for its purpose, schedule, recovery steps and read-only commands.</p>
    <div class="filters"><input type="search" id="search" aria-label="Search guide" maxlength="120"
      placeholder="Search backups, DNS, Docker, R7…" value="${esc(filters.query)}">
    <select id="category" aria-label="Filter topics"><option value="">All categories</option>
      ${categories.map(c=>`<option${c===filters.category?' selected':''}>${esc(c)}</option>`).join('')}</select>
    <button id="clear-filter">Clear</button></div></section>
    <div class="quick">
      ${[['I3','SSH access'],['P5','Backups'],['N2','Connectivity'],['R28','Daily report']].map(([key,title])=>
        `<a href="#guide/${key}">${title}<span aria-hidden="true"> →</span></a>`).join('')}
    </div>
    <div id="topics">${guideResults()}</div>`
}

function live(id, item, data, badge) {
  if (!data) return '<p>Waiting for a live snapshot. The guide is still available.</p>'
  const timer = data.timers.find(t=>t.name===item.timer)
  const check = data.report.find(r=>r.id===id)
  const latest = data.maintenance.find(r=>r.id===id)
  const checkText = check && detail(check,data,hint(check))
  const meta = latest?.ts ?? check?.evidence?.ts
  const rows=[]
  if (check) rows.push(['Latest result',badge(check.status)])
  if (meta) rows.push(['Observed',time(meta,true)])
  if (item.timer) {
    rows.push(['Timer', timer ? badge(timer.active?'ok':'failed',timer.active?'Active':'Inactive') : 'Unavailable'])
    rows.push(['Schedule',esc(timing(timer))])
    rows.push(['Last trigger',timer?.last ? time(timer.last,true) : 'Not recorded'])
    rows.push(['Next trigger',timer?.next ? time(timer.next,true) : 'Not scheduled'])
  }
  return `${rows.map(([title,value])=>`<div class="item"><span>${title}</span><strong>${value}</strong></div>`).join('')}
    ${checkText ? `<p>${esc(checkText)}</p>` : ''}
    ${item.timer?'<p>Trigger times refer to the parent timer. A trigger alone does not confirm the check ran successfully.</p>':''}
    ${!rows.length ? '<p>No individual live check for this topic. See System for measured service and tool status.</p>':''}`
}

export function guide(data,badge) {
  const key = location.hash.slice('#guide/'.length)
  if (!key) return guideIndex()
  const back='<a class="backlink" href="#guide">← All guide topics</a>'
  const match = entries.find(([id])=>encodeURIComponent(id)===key)
  if (!match) return back + '<p>This topic is unavailable in this release.</p>'
  const [id,t]=match
  return `${back}<div class="split article">
    <section class="panel">
      <small>${esc(t.category)} · ${esc(id)}</small>
      <h2>${esc(t.title)}</h2><p>${esc(t.purpose)}</p>
      <h3>What to expect</h3><p>${esc(t.interpretation)}</p>
      <h3>What to do</h3><p>${esc(t.action)}</p>
      <h3>Check from the Pi terminal</h3><code>${esc(t.command)}</code>
      <h3>Data and retention</h3><p>${esc(t.retention)}</p>
      ${t.dependencies.length ? '<h3>Depends on</h3><p>'+t.dependencies.map(ref=>guideLink(ref,catalog[ref]?.title||ref)).join(' · ')+'</p>' : ''}
    </section>
    <aside class="panel"><h2>Latest snapshot</h2>${live(id,t,data,badge)}
      <div class="related">${id==='D07'?'<a href="#network/report">Broadband report →</a>':id==='D09'?'<a href="#overview/help">Help at home →</a>':id==='F08'?'<a href="#system/compare">Compare periods →</a>':id==='F12'?'<a href="#system/workloads">Workloads →</a>':'<a href="#system">System →</a>'}<a href="#maintenance">Full report →</a></div>
    </aside></div>`
}
