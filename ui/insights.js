import {fmt, numeric, time} from './data.js'
import {guideLink} from './guide.js'
import {chart} from './charts.js'

const metrics = [
  ['temperature_c','Temperature','°C'],['cpu_busy_pct','CPU busy','%'],
  ['internet_ms','Internet','ms'],['gateway_ms','Gateway','ms'],
  ['internet','Internet loss','%'],['gateway','Gateway loss','%']
]
const count = n=>Number.isSafeInteger(n)&&n>=0?n:null
function reading(period,key,expected) {
  const samples=count(period?.samples)
  const loss=key==='internet'||key==='gateway'
  const n=count(loss?period?.[key+'_sent']:period?.counts?.[key])
  const lost=count(period?.[key+'_lost'])
  const value=loss?(n && lost!==null && lost<=n?100*lost/n:null):period?.[key]
  const usable=n>0 && samples>0 && numeric(value)
  return {value:usable?value:null, count:n, adequate:!!usable && samples>=expected*.8 && n>=expected*.8*(loss?2:1)}
}
export function compare(current,baseline,hours) {
  return metrics.map(([key,title,unit])=>{
    const a=reading(current,key,hours*60), b=reading(baseline,key,hours*60)
    return {title,unit,a,b,delta:a.adequate && b.adequate?a.value-b.value:null}
  })
}
export function comparison(data,period,reference) {
  const h=[1,6,24,168].find(n=>String(n)===period)||1
  const options=[...(h===1?[['hour','1h ago',1]]:h===6?[['previous','6h ago',6]]:[]),
    ...(h<=24?[['day','1d ago',24]]:[]),['week','7d ago',168]]
  const [key,,offset]=options.find(([id])=>id===reference)||options[0]
  const c=data.comparisons, end=c?.end
  const now=c?.windows?.[h]?.current, prev=c?.windows?.[h]?.[key]
  const controls=`<div class="choices"><div>Window ${[1,6,24,168].map(n=>`<a href="#system/compare/${n}" aria-current="${n===h}">${n===168?'7d':n+'h'}</a>`).join('')}</div>
    <div>Compare with ${options.map(([id,label])=>`<a href="#system/compare/${h}/${id}" aria-current="${key===id}">${label}</a>`).join('')}</div></div>`
  const head=`<div class="row"><h2>Period comparison</h2>${guideLink('F08','Method')}</div>${controls}`
  if(!numeric(end)||!now||!prev) return `<section class="panel">${head}<p class="empty">Waiting for completed hourly summaries.</p></section>`
  const stale=end>data.ts+60 || data.ts-end>7200
  const windowLabel=(title,window,t)=>`<div><b>${title}</b> · ${fmt(count(window.samples),0)} / ${fmt(h*60,0)} readings<span class="detail">${time(t-h*3600,true)} – ${time(t,true)}</span></div>`
  const cell=(r,unit)=>`<span>${numeric(r.value)?fmt(r.value,2)+' '+unit:'—'}<small>n = ${fmt(r.count,0)}</small></span>`
  return `<section class="panel comparison">${head}
    ${stale?'<p class="note">Summary out of date. Changes withheld.</p>':''}
    <div class="periods">${windowLabel('Latest',now,end)}${windowLabel('Earlier',prev,end-offset*3600)}</div>
    <div class="compare-line"><b>Mean / loss</b><b>Latest</b><b>Earlier</b><b>Change</b></div>
    ${compare(now,prev,h).map(({title,unit,a,b,delta})=>`<div class="compare-line"><b>${title}</b>${cell(a,unit)}${cell(b,unit)}
      <strong>${!stale&&numeric(delta)?(delta>=.005?'+':'')+fmt(delta,2)+' '+(unit==='%'?'pp':unit):'—'}</strong></div>`).join('')}
    <p class="note">Latest minus earlier. Counts are readings, timed readings for latency and packets sent for loss. Change requires 80% coverage in both windows for readings and each metric. Percentage changes use percentage points (pp).</p></section>`
}

export function workloads(data,week=false) {
  const step=week?3600:900, buckets=week?168:96
  const w=week?data.workloads?.week:data.workloads, end=Math.floor(data.ts/step)*step
  const start=end-(buckets-1)*step
  const head=`<section class="panel"><div class="row"><h2>Workloads</h2>${guideLink('F12','Method')}</div>
    <div class="choices"><div><a href="#system/workloads" aria-current="${!week}">24 hours</a><a href="#system/workloads/week" aria-current="${week}">7 days</a></div></div>
    <p class="note">${week?'Hourly means · Partial hours include fewer than four observations':'15-minute buckets'} · CPU is per core. Memory is relative to each container limit. Gaps mean no reading.</p></section>`
  if(!w?.groups || w.step!==step) return head+'<p class="empty">No labelled workload data yet. Check the container schedule.</p>'
  return head+`<p class="note">Last collection · ${time(data.workloads.ts,true)}${!numeric(data.workloads.ts)||data.workloads.ts>data.ts+60||data.ts-data.workloads.ts>2700?' · Check freshness':''}</p>`+
    [['proxy','Traefik'],['files','Static server']].map(([key,title])=>{
      const rows=new Map()
      for (const r of Array.isArray(w.groups[key])?w.groups[key]:[]) {
        if(Array.isArray(r) && numeric(r[0])) rows.set(r[0],r)
      }
      const series=Array.from({length:buckets},(_,i)=>{
        const ts=start+i*step
        const point=rows.get(ts)
        return {ts,point,count:week?count(point?.[3])??0:undefined,expected:4}
      })
      return '<div class="pair">'+['CPU','Memory'].map((metric,i)=>{
        const read=r=>r.count!==0 && numeric(r.point?.[i+1]) && r.point[i+1]>=0?r.point[i+1]:null
        const n=series.filter(r=>numeric(read(r))).length
        const partial=week?series.filter(r=>r.count>0 && r.count<4).length:0
        return chart(title+' · '+metric,'%',series,start,end,[[metric,read]],step+1,null,[],week?168:24,'',n+' / '+buckets+' buckets'+(partial?' · '+partial+' partial':''))
      }).join('')+'</div>'
    }).join('')
}
