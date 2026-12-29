import {duration, fmt, numeric, time} from './data.js'

const jobs = {
  P4:'health', P5:'snapshot', R1:'history', R4:'health', R6:'reliability', R7:'history',
  R8:'reliability', R9:'reliability', R10:'docker-cache', R11:'apt-cache', R12:'maintenance',
  R13:'reliability', R14:'reliability', 'R15/R16':'history', R19:'speedtest',
  R23:'maintenance', R24:'containers', R25:'maintenance', R26:'maintenance', R27:'maintenance', R28:'reliability'
}
const daily = new Set(['R6','R8','R9','R13','R14','R28'])
const weekly = new Set(['R12','R25','R26','R27'])
const priority = ['failed','error','unavailable','stale','review','unknown','skipped','learning','pending','ok']
const rank = status => priority.indexOf(status)
export const actionable = row => !['learning','pending','ok'].includes(row.status)

export function sections(data) {
  const rows = data.report.map(row=>{
    const timer = data.timers.find(t=>t.name===jobs[row.id])
    // A scheduled label needs an enabled timer with a future run.
    if (row.status === 'pending' && !(timer?.active && timer.next > data.ts)) {
      return {...row,status:'unavailable'}
    }
    return row
  }).sort((a,b)=>rank(a.status)-rank(b.status))
  const failedChecks = Object.entries(data.health.checks || {}).filter(([,ok])=>ok===false).map(([id])=>({id,status:'failed',service:true}))
  const stopped = data.timers.filter(t=>t.active===false).map(t=>({id:t.name,status:'failed',timer:true}))
  // Replace the aggregate health warning only when we have the underlying failed checks.
  const attention = rows.filter(r=>actionable(r) && !(r.id==='P4' && failedChecks.length && r.status==='review'))
  return {
    attention:[...failedChecks,...stopped,...(data.job_history?.jobs || [])
      .filter(j=>['missed','late','failed'].includes(j.state))
      .map(j=>({id:j.name, status:j.state==='late'?'review':'failed',observation:j.state})),...attention],
    upcoming:rows.filter(r=>['learning','pending'].includes(r.status)),
    passing:rows.filter(r=>r.status==='ok')
  }
}

function result(status, ms) {
  if (!['ok','timeout','error'].includes(status)) return 'unavailable'
  const detail = numeric(ms) ? ' (' + fmt(ms,0) + ' ms)' : ''
  return (status === 'timeout' ? 'timed out' : status === 'ok' ? 'passed' : 'failed') + detail
}

function dnsDetails(r, s, e) {
  const info = [
    'Headscale lookup ' + result(r.headscale_dns_status,r.headscale_dns_ms),
    'Public control ' + result(r.dns_status,r.dns_ms)
  ]
  if (r.headscale_hosts_override || e.local_override) {
    info.push('Local override active')
    const pin = {ok:'verified',unavailable:'unavailable',removed:'removed',mismatch:'mismatch'}
    info.push('Override audit '+(Object.hasOwn(pin,e.pin_status)?pin[e.pin_status]:'awaiting result')+
      (e.pin_ts?' '+time(e.pin_ts,true):''))
  }
  if (r.headscale_hosts_override || r.headscale_resolver_status) {
    info.push('DNS only ' + result(r.headscale_resolver_status,r.headscale_resolver_ms))
  }
  if (r.tailscale === false) info.push('Tailscale down')
  for (const [count, last, name] of [
    [s.lookup_failures,s.last_lookup_failure_ts,'OS lookup'],
    [s.dns_only_failures,s.last_dns_only_failure_ts,'DNS-only']
  ]) {
    if (count > 0) info.push(`${fmt(count)} ${name} failure${count===1?'':'s'} in 24h, last ${time(last,true)}`)
  }
  return info
}

function reachability(e, s) {
  const info = ['Last 24h']
  for (const name of ['internet','gateway']) {
    if (e[name+'_sent'] > 0 && numeric(e[name+'_lost'])) {
      info.push(`${fmt(e[name+'_lost'])}/${fmt(e[name+'_sent'])} ${name} probes lost`)
    } else info.push('No counted '+name+' probes')
  }
  for (const [key,label] of [['local_suspected','possible local'],['upstream_suspected','possible upstream'],
    ['resolver_suspected','public DNS'],['ambiguous','inconclusive']]) {
    if (e[key] > 0) info.push(fmt(e[key])+' '+label+' observations')
  }
  const last = e.last_issue_ts ?? s.last_issue_ts
  if (last) info.push('Last exception '+time(last,true))
  return info
}

const nextSteps = {
  R1:'Check the OS lookup and DNS-only results in System.',
  R7:'Compare writes with the daily budget.',
  R8:'Check space before adding more data.',
  R10:'Review Docker availability and the build cache job.',
  R11:'Check whether another package operation was running.',
  R13:'Check the local file survey for incomplete coverage or growth.',
  'R15/R16':'Check Network → Events. Headscale lookups are tracked separately under R1.',
  R19:'Compare recent results in Network → Recent speed tests.'
}

export function detail(row, data, fallback) {
  const {id, status, evidence:e={}} = row
  if (row.runtime) return row.runtime
  if (row.observation) return 'Last observed run: '+row.observation+'. See Maintenance → Timers.'
  if (row.timer) return 'Timer inactive. Check the schedule on the Pi.'
  if (row.service) return 'Current device health check failed.'
  const timer = data.timers.find(t=>t.name===jobs[id])
  const info = []
  if (id==='R1') info.push(...dnsDetails(data.latest,data.summary,e))
  if (id==='R1' && (data.latest.headscale_hosts_override || e.local_override)) {
    const audit = data.timers.find(t=>t.name==='control-pin')
    if (audit?.next > data.ts) info.push('Next daily pin audit '+time(audit.next,true))
    if (e.pin_ts && data.ts-e.pin_ts > 36*3600) info.push('Audit overdue')
  }
  if (id==='R1' && e.ts) info.push('Sample '+time(e.ts,true))
  if (id==='R15/R16' && numeric(e.samples)) info.push(...reachability(e,data.summary))
  if (id==='R7') {
    if (numeric(e.sd_written_bytes)) info.push(fmt(e.sd_written_bytes/2**30,3)+' GiB written')
    if (numeric(e.budget_gib)) info.push(fmt(e.budget_gib)+' GiB daily budget')
    if (numeric(e.observed)) info.push(duration(e.observed)+' observed in 24h')
    if (status==='learning' && numeric(e.required)) info.push(duration(e.required)+' needed')
  }
  if (['R8','R13','R19'].includes(id) && numeric(e.observed) && numeric(e.required)) {
    info.push(status==='learning' ? `${fmt(e.observed)} of ${fmt(e.required)} daily samples` : `${fmt(e.observed)} daily samples`)
  }
  if (id==='R8' && numeric(e.days_to_floor)) info.push(fmt(e.days_to_floor)+' days to 8 GiB free')
  if (id==='R13' && numeric(e.growing_files)) info.push(fmt(e.growing_files)+' new or growing files ≥64 MiB')
  if (id==='R19' && numeric(e.baseline_days) && numeric(e.pair_days)) {
    info.push(fmt(e.baseline_days)+' baseline days, '+fmt(e.pair_days)+' comparison days')
  }
  if (id==='R19' && status==='review' && data.summary.speed?.status==='regression') info.push('Two consecutive degraded tests')
  if (id==='R10' && numeric(e.reclaimable_before_bytes)) info.push(fmt(e.reclaimable_before_bytes/2**30,2)+' GiB reclaimable at check')
  if (id==='R11' && numeric(e.archives)) info.push(fmt(e.archives)+' obsolete archives')
  if (status==='learning' && e.earliest_ts > data.ts) info.push('Earliest estimate '+time(e.earliest_ts,true))
  if (daily.has(id)) info.push(e.ts ? 'Daily report '+time(e.ts,true) : 'Daily report')
  if (status==='pending') info.push(e.ts?'Dry run '+time(e.ts,true):'Waiting for the first scheduled run')
  if (id==='R7' && status==='unavailable') info.push('Insufficient coverage in the rolling window')
  if (id==='R13' && status==='unavailable') info.push('Incomplete daily file survey')
  if (id==='R8' && numeric(data.latest.free_bytes)) info.push(fmt(data.latest.free_bytes/2**30)+' GiB free now')
  if (actionable(row)) info.push(nextSteps[id] || fallback)
  if (timer && status!=='ok') {
    if (!timer.active) info.push('Timer inactive')
    else if (timer.next > data.ts) info.push((weekly.has(id)?'Next eligibility check ':'Next run ')+time(timer.next,true))
    else if (timer.name !== 'history') info.push('Next run unavailable')
  }
  return info.filter(Boolean).join(' · ')
}
