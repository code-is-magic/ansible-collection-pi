import {escape as esc,numeric,staleReasons,time} from './data.js'

export const reviewKey='demo-pi.reviews.v1'
export const states=['Open','Investigating','Deferred','Resolved']
const reach='R15/R16'
const causes=['local_suspected','upstream_suspected','resolver_suspected','ambiguous']
const count=n=>Number.isSafeInteger(n)&&n>=0
const maxRecords=96
const maxText=500

// Normal polling timestamps and growing packet denominators are not new findings.
export function identity(row,d) {
  const e=row.evidence||{}
  const type=row.service?'health':row.timer?'timer':row.observation?'job':'check'
  const run=row.observation&&d.job_history?.jobs.find(j=>j.name===row.id)
  const evidence=row.id===reach?
    [d.summary.last_issue_ts,e.last_issue_ts,e.gateway_lost,e.internet_lost,...causes.map(k=>e[k])]:
    run?[row.observation,run.due]:Object.keys(e).sort()
      .filter(k=>numeric(e[k]) && !(k==='ts'&&['R1','R7'].includes(row.id)))
      .map(k=>[k,e[k]])
  return JSON.stringify([type,row.id,row.status,evidence])
}

// Only an identifiable, isolated, recovered packet miss can leave attention.
export function recovered(row,d,now,failed) {
  if(row.id!==reach || row.status!=='review' || failed || d.errors || staleReasons(d,now).length) return false
  const e=row.evidence||{},s=d.summary,r=d.latest,t=s.last_issue_ts
  if(!count(r.ts)||!count(d.health.ts)||!count(t)||t<=0||Math.max(now,d.ts)-t>=86400 || t>now ||
     e.last_issue_ts!=null&&e.last_issue_ts!==t || !count(e.ts)||e.ts!==r.ts || e.ts-t<120 ||
     !count(e.samples)||e.samples<3||s.samples!==e.samples||s.classifications?.reachable!==e.samples ||
     causes.some(k=>e[k]!==0||s.classifications[k]!==0)) return false
  if(!Array.isArray(d.events)||!numeric(r.gateway_ms)||!numeric(r.internet_ms)||r.dns_status!=='ok'||r.tailscale!==true ||
     d.freshness.history?.status!=='ok'||d.freshness.health?.status!=='ok'||d.health.ok!==true ||
     d.resilience?.clock?.state!=='ok'||d.resilience?.freshness?.status!=='ok' ||
     d.events.some(event=>['internet','gateway','dns','monitor gap','reboot'].includes(event.kind)
       && (!event.end||event.end>=t))) return false
  return e.internet_lost+e.gateway_lost===1 && ['gateway','internet'].every(k=>{
    const sent=e[k+'_sent'],lost=e[k+'_lost']
    return count(sent)&&sent>=4&&sent<=2*e.samples&&count(lost)&&s.loss?.[k]?.sent===sent&&s.loss[k].lost===lost
  })
}

function valid(record) {
  return record && typeof record.key==='string'&&record.key.length<=1024&&typeof record.id==='string'&&record.id.length<=100&&
    states.includes(record.state)&&count(record.updated)&&typeof record.comment==='string'&&record.comment.length<=maxText&&
    typeof record.active==='boolean'&&typeof record.acknowledged==='boolean'
}
export function ledger(storage=()=>window.localStorage) {
  let records=[],previous=null,serialized=null,error='',notice=''
  function load(){
    try {
      serialized=storage().getItem(reviewKey)
      const raw=serialized===null?[]:JSON.parse(serialized)
      if(!Array.isArray(raw)||raw.length>maxRecords||!raw.every(valid)) throw Error()
      records=raw
    } catch {
      records=[]
      error='Local reviews unavailable. Check browser storage. All findings remain visible.'
    }
  }
  function save(next,message,undo=true){
    try {
      const store=storage()
      if(store.getItem(reviewKey)!==serialized) throw Error()
      const output=JSON.stringify(next.slice(0,maxRecords))
      store.setItem(reviewKey,output)
      if(store.getItem(reviewKey)!==output) throw Error()
      serialized=output
      previous=undo?records:null
      records=next.slice(0,maxRecords)
      notice=message
      return true
    } catch {
      error='Review not saved. Reload and check browser storage. All findings remain visible.'
      previous=null
      return false
    }
  }
  load()
  return {
    get error(){return error},get notice(){return notice},get undoable(){return !!previous},
    get past(){return records.filter(r=>!r.active)},
    sync(){previous=null;notice='';error='';load()},
    undo(){return !!previous&&save(previous,'Change undone.',false)},
    remove(record){return save(records.filter(r=>r!==record),'Past review removed.')},
    update(rows,state,comment,now) {
      if(error||!states.includes(state)||!rows.length||rows.length>maxRecords) return false
      const keys=new Set(rows.map(r=>r.key))
      const edits=rows.map(r=>({key:r.key,id:r.id,state,updated:now,active:true,acknowledged:r.eligible===true,
        comment:comment===undefined?r.review?.comment||'':comment.trim()}))
      if(!edits.every(valid)) return false
      const retained=records.filter(r=>!r.active||!keys.has(r.key))
      return save([...edits,...retained],`${rows.length} ${rows.length===1?'review':'reviews'} saved on this browser.`)
    },
    group(groups,d,now,failed) {
      const keys=new Set(groups.attention.map(r=>identity(r,d)))
      // Retire observed recoveries so the same service failing later starts open.
      if(!error&&!failed&&!d.errors&&!staleReasons(d,now).length&&records.some(r=>r.active&&!keys.has(r.key))) {
        save(records.map(r=>r.active&&!keys.has(r.key)?{...r,active:false}:r),'',false)
      }
      const attention=[],reviewed=[]
      for(const row of groups.attention) {
        const key=identity(row,d)
        const review=error?undefined:records.find(r=>r.active&&r.key===key&&r.id===row.id)
        const eligible=recovered(row,d,now,failed)
        const handled=eligible&&review?.acknowledged&&['Deferred','Resolved'].includes(review?.state)&&review.updated>=d.summary.last_issue_ts&&review.updated<=now
        const bucket=handled?reviewed:attention
        bucket.push({...row,key,review,eligible})
      }
      return {...groups,attention,reviewed}
    }
  }
}

const options=state=>states.map(s=>`<option${s===state?' selected':''}>${s}</option>`).join('')
const scope='Local to this browser and address. No sync. Keep secrets out of comments.'
export function reviewDialog(row,title,save) {
  const dialog=document.createElement('dialog')
  dialog.className='summary-box review-dialog'
  dialog.setAttribute('aria-labelledby','review-title')
  dialog.innerHTML=`<h2 id="review-title">${esc(title)}</h2>
    <p class="note">${row.eligible?'Deferred or resolved moves this recovered exception to Reviewed until it leaves the 24-hour window.':'This finding stays in attention while active or uncertain.'} Measurements never change.</p>
    <label>Review state<select id="review-state">${options(row.review?.state)}</select></label>
    <label>Comment · up to 500 characters<textarea id="review-comment" autocomplete="off" maxlength="500" spellcheck="false"></textarea></label>
    <p class="note">${scope}</p><p role="alert"></p>
    <div><button id="review-clear">Clear comment</button><button id="review-cancel">Cancel</button><button id="review-save">Save review</button></div>`
  const text=dialog.querySelector('textarea')
  text.value=row.review?.comment||''
  dialog.querySelector('#review-clear').onclick=()=>{text.value='';text.focus()}
  dialog.querySelector('#review-cancel').onclick=()=>dialog.close()
  dialog.querySelector('#review-save').onclick=()=>{
    const error=save(dialog.querySelector('select').value,text.value)
    if(error) dialog.querySelector('[role=alert]').textContent=error
    else dialog.close()
  }
  dialog.onclose=()=>{dialog.remove();document.querySelector('#review-undo')?.focus({preventScroll:true})}
  document.body.append(dialog)
  dialog.showModal()
}

export function reviewPanel(rows,store,selected,bulk,fold) {
  if(store.error) return `<p class="review-warning" role="alert">${store.error}</p>`
  const feedback=store.undoable?`<div class="review-feedback"><span role="status">${store.notice}</span><button id="review-undo">Undo</button></div>`:''
  const past=store.past
  const history=past.length?fold('reviews','Past reviews',past.length,past.map((r,i)=>
    `<div class="item"><span>${esc(r.id)} · ${r.state} · ${time(r.updated,true)}<span class="detail">${esc(r.comment)}</span></span>
    <button data-remove="${i}" aria-label="Remove past review for ${esc(r.id)}">Remove</button></div>`).join('')):''
  const controls=rows.length?`<div class="review-controls"><label><input type="checkbox" id="review-all" ${selected.size===rows.length?'checked':''}> Select all (${rows.length})</label>
    <select aria-label="Bulk review state" id="bulk-state">${options(bulk)}</select>
    <button id="bulk-save" ${selected.size?'':'disabled'}>Mark ${selected.size} as ${bulk}</button></div>
    <p class="note">${scope} Active findings stay visible. <a href="#guide/R15a">How reviews work ↗</a></p>`:''
  return `<div class="review-panel">${feedback}${controls}${history}</div>`
}
