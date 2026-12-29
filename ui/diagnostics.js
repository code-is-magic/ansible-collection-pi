import {numeric, staleReasons} from './data.js'

// Construct from a closed vocabulary. No arbitrary messages or identifiers are copied.
const checks = {
  S04:'History integrity',S10:'Space reserve',S11:'Power incidents',S03:'Storage mode',S05:'Clock confidence',S09:'Update delivery',
  P4:'Device health',P5:'Backup',R1:'Control lookup',R2:'Reboot request',R3:'Shutdown',R4:'Services',
  R5:'Boot timing',R6:'Drift',R7:'Write budget',R8:'Disk forecast',R9:'Journal',R10:'Build cache',
  R11:'Package cache',R12:'Restore',R13:'File growth',R14:'Inodes','R15/R16':'Reachability',
  R19:'Speed trend',R23:'Audit',R24:'Container usage',R25:'Image updates',R26:'Editor storage',
  R27:'Tool updates',R28:'Daily report'
}
const allowed=['ok','learning','pending','unknown','review','unavailable','skipped','stale','failed','error']
const utc = ts=>Number.isSafeInteger(ts)&&ts>0&&ts<1e11 ? new Date(ts*1000).toISOString().slice(0,19)+'Z' : 'unknown'
const pct = n=>numeric(n)&&n>=0&&n<=100 ? n.toFixed(1)+'%' : 'unknown'
const state = value=>value===true?'up':value===false?'down':'unknown'

export function diagnosticSummary(data, failed, now) {
  const lines=[`Snapshot ${utc(data.ts)} · Latest reading ${utc(data.latest.ts)}`]
  const stale=staleReasons(data,now)
  if (failed) lines.push('Refresh failed. Last available snapshot follows.')
  if (data.errors) lines.push('Some sources unavailable.')
  if (stale.length) lines.push('Missing or stale: '+stale.join(', '))
  const runtime=data.resilience
  if (runtime) {
    lines.push('Runtime observation: '+utc(runtime.ts))
    if (runtime.storage?.read_only===true) lines.push('Read-only storage observed')
    const c=runtime.clock
    if (Number.isSafeInteger(c?.jump_s) && Math.abs(c.jump_s)>=30) {
      lines.push('Unreliable clock interval: '+utc(c.unreliable_from)+' to '+utc(c.unreliable_to))
    }
    lines.push('Index refresh: '+utc(runtime.updates?.index_ts)+' · Upgrade cycle: '+utc(runtime.updates?.install_ts))
  } else lines.push('Runtime evidence unavailable')
  const summary=data.summary
  lines.push(`Health export: ${data.health.ok===true?'passing':data.health.ok===false?'failed':'unknown'} · Tunnel: ${state(data.latest.tailscale)}`)
  lines.push(`24h probe loss: internet ${pct(summary.loss?.internet?.pct)}, gateway ${pct(summary.loss?.gateway?.pct)}`)
  if (data.job_history && Array.isArray(data.job_history.jobs)) {
    const jobs=data.job_history.jobs
    const findings=['missed','late','failed','disabled','unknown']
      .map(state=>[state,jobs.filter(j=>j.state===state).length])
      .filter(([,n])=>n).map(([state,n])=>n+' '+state)
    if (findings.length) lines.push('Timer sample '+utc(data.job_history.ts)+': '+findings.join(', '))
  }
  const totals=new Map(), findings=[]
  for (const row of data.report) {
    const status=allowed.includes(row.status)?row.status:'unknown'
    totals.set(status,(totals.get(status)||0)+1)
    if (!['ok','pending','learning'].includes(status)) {
      const label=typeof row.id==='string'&&Object.hasOwn(checks,row.id)?checks[row.id]:'Other check'
      findings.push(label+' — '+status)
    }
  }
  lines.push('Checks: '+([...totals].map(([s,n])=>n+' '+s).join(', ')||'unavailable'))
  lines.push(...findings.slice(0,8))
  if (findings.length>8) lines.push('Further findings: '+(findings.length-8))
  const versions=[]
  for (const key of ['python','docker','node','pnpm','uv','tailscale']) {
    const version=data.versions[key]
    if (typeof version==='string' && /^\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(version)) versions.push(key+' '+version)
  }
  if (versions.length) lines.push('Versions: '+versions.join(', '))
  return lines.join('\n')
}

export function showDiagnostics(data,failed) {
  const dialog=document.createElement('dialog')
  dialog.className="summary-box"
  dialog.setAttribute('aria-labelledby','summary-title')
  dialog.innerHTML=`<h2 id="summary-title">Diagnostic summary</h2>
    <p class="note">Review before sharing. Includes timestamps, statuses and versions. No addresses or raw logs.</p>
    <textarea readonly aria-label="Diagnostic summary text"></textarea>
    <p class="note" role="status">Use Copy text or select and copy manually.</p>
    <div><button id="close-summary">Close</button><button id="copy-summary">Copy text</button></div>`
  const text=dialog.querySelector('textarea')
  const feedback=dialog.querySelector('[role=status]')
  text.value=diagnosticSummary(data,failed,Date.now()/1000)
  dialog.querySelector('#close-summary').onclick=()=>dialog.close()
  dialog.querySelector('#copy-summary').onclick=async()=>{
    text.focus()
    text.select()
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text.value)
      else if (!document.execCommand?.('copy')) throw Error('Manual copy required')
      feedback.textContent='Copied to clipboard.'
    } catch {
      feedback.textContent='Text selected. Use ⌘C, Ctrl+C or the device Copy menu.'
    }
  }
  dialog.onclose=()=>{dialog.remove(); document.querySelector('#diagnostics')?.focus({preventScroll:true})}
  document.body.append(dialog)
  dialog.showModal()
}
