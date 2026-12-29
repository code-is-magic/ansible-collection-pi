import {fmt,numeric,time} from './data.js'

const day=86400
const valid=t=>Number.isSafeInteger(t)&&t>0&&t<1e11
const stamp=t=>valid(t)?new Date(t*1000).toISOString().slice(0,16).replace('T',' '):'Unknown'
const stale=(d,now,failed)=>failed || !valid(d?.ts) || now-d.ts>180 || d.ts-now>60
const gap=e=>e.kind==='monitor gap'||e.kind==='reboot'
const choices=(label,items)=>`<div class="choices"><div aria-label="${label}" role="group">${items.map(([hash,text,on])=>
  `<a href="#${hash}" aria-current="${on}">${text}</a>`).join('')}</div></div>`
const advice={
  missing:['No reading close enough','I can\u2019t tell from here just now. Is the same thing happening on a second device?'],
  local:['No reply from the router or the internet','It might be the connection at home. What lights can you see on the router?'],
  public:['The router replied but the internet check didn\u2019t','The connection might have dropped. Is the internet working on any other device?'],
  dns:['The internet replied but a website lookup failed','There might be trouble opening websites. Can you try a different website?'],
  partial:['The internet replied, but some checks are missing','Can you tell me which app or website is giving you trouble?'],
  reached:['The monitor could reach the internet','The connection looked OK when checked. Is it just one app or are other things affected too?']
}

export function atTime(d,target,current=false) {
  if(!d || !valid(target) || d.events.some(e=>gap(e)&&e.start<target&&(!e.end||e.end>target))) return null
  const clock=d.resilience?.clock
  if(clock?.synced===false || target>=clock?.unreliable_from && target<=clock?.unreliable_to) return null
  const samples=[d.latest,...d.history]
  for(const e of d.events) for(const row of e.replay||[]) {
    if(Array.isArray(row)) samples.push({ts:row[0],gateway_ms:row[1],internet_ms:row[2],dns_status:row[4]})
  }
  const r=samples.filter(r=>valid(r?.ts)&&r.ts<=d.ts&&Math.abs(r.ts-target)<=(current?180:240))
    .sort((a,b)=>Math.abs(a.ts-target)-Math.abs(b.ts-target)||b.ts-a.ts)[0]
  if(!r) return null
  const internet=numeric(r.internet_ms),router=numeric(r.gateway_ms)
  const key=internet?['error','timeout'].includes(r.dns_status)?'dns':router&&r.dns_status==='ok'?'reached':'partial'
    : r.internet_ms!==null?'missing':router?'public':r.gateway_ms===null?'local':'missing'
  return {key,ts:r.ts}
}

export function help(d,offset,now,failed) {
  const minutes=offset==='60'?60:offset==='15'?15:0
  const target=now-minutes*60
  const old=stale(d,now,failed)
  const latest=old?null:atTime(d,now,true)
  const then=minutes?atTime(d,target):latest
  const [result,suggestion]=advice[then?.key||'missing']
  const reply=!latest?advice.missing[1]:minutes && then?.key==='reached' && latest.key!=='reached'?advice[latest.key][1]:suggestion
  return `<section class="panel family help">
    <h2>When did they text?</h2>
    ${choices('Time of text',[[0,'Now'],[15,'15 min ago'],[60,'1 hour ago']].map(([n,label])=>['overview/help/'+n,label,n===minutes]))}
    <div class="reading"><small>${then?'Observed '+time(then.ts,true):'Requested '+time(target,true)}</small>
      <h2>${result}</h2>
      ${minutes?`<p><b>Now</b> · ${advice[latest?.key||'missing'][0]}${latest?' at '+time(latest.ts):''}</p>`:''}
      ${old?'<p>Live status unavailable. Older readings cannot confirm what is happening now.</p>':''}
      <p class="note">One check from the home monitor can miss short drops and problems on another device.</p></div>
    <label for="reply">Suggested reply</label>
    <textarea id="reply" autocomplete="off" spellcheck="false" rows="3" aria-describedby="reply-note">${reply}</textarea>
    <div class="reply-actions"><button id="select-reply">Select text</button><button id="reset-reply">Use latest suggestion</button></div>
    <p class="note" id="reply-note">Edit and copy it yourself. Nothing is sent or saved. Leaving this view clears edits.</p>
    <a href="#network">See network readings →</a></section>`
}

const counter=n=>Number.isSafeInteger(n)&&n>=0
function loss(w,key) {
  const sent=w[key+'_sent'],lost=w[key+'_lost']
  return counter(sent)&&sent>0&&counter(lost)&&lost<=sent?
    `${fmt(lost,0)} / ${fmt(sent,0)} lost · ${lost&&lost/sent<.00005?'&lt;0.01':fmt(lost*100/sent,2)}%`:'No measured packets'
}
const eventNames={gateway:'Router did not reply or no route',internet:'Internet probes did not reply',dns:'Website lookup failed',
  'monitor gap':'Monitoring gap',reboot:'Monitor restarted'}
function incident(e) {
  const description=gap(e)?'No monitoring':e.result==='recovered'&&valid(e.end)?'Reply resumed':e.result==='open'?'No recovery recorded':'Recovery unknown'
  return `<li><b>${eventNames[e.kind]}</b><span>${stamp(e.start)} · ${description}${valid(e.end)?' · '+stamp(e.end):''}</span></li>`
}
export function broadband(d,period,now,failed) {
  const days=period==='30'?30:7,source=d.broadband
  const start=(Math.floor(d.ts/day)-days+1)*day
  const w=source?.windows?.[days]
  const measured=valid(w?.end)&&valid(w?.start)&&w.end-w.start===days*day&&counter(w.samples)&&w.samples>0
  const speeds=new Map()
  for(const r of Array.isArray(source?.daily)?source.daily:[]) {
    if(!valid(r?.ts)||r.ts<start||r.ts>d.ts||![r.download_mbps,r.upload_mbps,r.latency_ms].every(n=>numeric(n)&&n>=0)) continue
    const date=Math.floor(r.ts/day)
    if(!(speeds.get(date)?.ts>=r.ts)) speeds.set(date,r)
  }
  const records=[...speeds.values()].sort((a,b)=>b.ts-a.ts)
  const since=d.coverage?.events_since
  const dates=stamp(start).slice(0,10)+' to '+stamp(d.ts).slice(0,10)
  const events=d.events.filter(e=>Object.hasOwn(eventNames,e.kind)&&valid(e.start)&&e.start<=d.ts&&e.start>=start)
  const link=d.latest?.interface==='wlan0'?'Wi-Fi':d.latest?.interface==='eth0'?'Ethernet':'unknown'
  const staleReport=stale(d,now,failed)
  return `<section class="panel family report-tools">
    ${choices('Report period',[7,30].map(n=>['network/report/'+n,n+' days',n===days]))}
    <button id="print-report">Print or save PDF</button>
    <p class="note">Check print preview and turn off browser headers and footers to remove the page address.</p>
  </section>
  <article class="panel family broadband">
    <h2>Home broadband · ${days} days</h2>
    <p>Generated ${stamp(d.ts)} UTC · All times UTC</p>
    ${staleReport?'<p><b>Saved readings only. The latest snapshot is out of date or could not be refreshed.</b></p>':''}
    <p>Monitor connection at the latest reading: ${link}. The connection may have changed. Wi-Fi, local equipment and the test server can affect results. These checks cannot establish the cause of a fault.</p>
    <h3>Packet tests</h3>
    ${measured?`<p>${stamp(w.start)} to ${stamp(w.end)} · Current hour excluded</p>
    <p><b>${fmt(w.samples,0)} of ${fmt(days*1440,0)} expected minute readings</b>${w.samples<days*1440||w.gateway_sent<days*2880||w.internet_sent<days*2880?' · Partial coverage':''}
    ${d.ts-w.end>7200||w.end>d.ts?' · Check summary date':''}</p>
    <dl><dt>Internet</dt><dd>${loss(w,'internet')}</dd><dt>Router</dt><dd>${loss(w,'gateway')}</dd></dl>
    <p>Packet loss counts unanswered primary probes. It does not measure minutes offline.</p>`:'<p>No packet summary available for this period.</p>'}
    <h3>Recorded interruptions and monitoring gaps</h3>
    <p>${valid(since)?'Records from '+stamp(Math.max(start,since))+' to '+stamp(d.ts)+'.':'Event coverage unknown.'}
    Limited to the latest 40 events across all checks. ${d.coverage?.events_truncated?'Older events were omitted.':''}
    An internet event means both test destinations failed to reply.</p>
    ${events.length?'<ul>'+events.map(incident).join('')+'</ul>':'<p>No matching events in the available records. Short drops can go undetected.</p>'}
    <h3>Daily speed tests</h3>
    <p>${dates} · ${records.length} of ${days} dates with a result. Latest test per date, including today so far.</p>
    ${records.length?`<table><thead><tr><th>UTC</th><th>Down<br>Mbps</th><th>Up<br>Mbps</th><th>Latency<br>ms</th></tr></thead>
      <tbody>${records.map(r=>`<tr><td>${stamp(r.ts)}</td><td>${fmt(r.download_mbps,2)}</td><td>${fmt(r.upload_mbps,2)}</td><td>${fmt(r.latency_ms,2)}</td></tr>`).join('')}</tbody></table>`:''}
  </article>`
}
