import {operationChecks} from './operations.js'
import {runtimeChecks} from './resilience.js'
export const numeric = Number.isFinite
export const fmt = (n, digits = 1) => numeric(n) ? n.toLocaleString('en-IE', {maximumFractionDigits: digits}) : '—'
export const escape = value => String(value ?? '—').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c])
const date = (options) => new Intl.DateTimeFormat('en-GB', {timeZone: typeof PI_TIMEZONE==='string'?PI_TIMEZONE:'UTC', hourCycle: 'h23', ...options})
const clock = date({hour:'2-digit', minute:'2-digit'})
const day = date({day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'})
export function time(ts, full = false) {
  return numeric(ts) && ts > 0 && ts < 1e11 ? (full ? day : clock).format(ts * 1000) : '—'
}
export function duration(seconds) {
  if (!numeric(seconds) || seconds < 0) return '—'
  if (seconds < 60) return Math.floor(seconds) + 's'
  const mins = Math.floor(seconds/60)
  return mins >= 1440 ? Math.floor(mins/1440) + 'd ' + Math.floor(mins/60)%24 + 'h'
    : (mins >= 60 ? Math.floor(mins/60) + 'h ' : '') + mins%60 + 'm'
}
export const usage = (available, total) => numeric(total) && total > 0 && numeric(available) && available >= 0 && available <= total
  ? 100 * (1 - available / total) : null
const list = a => Array.isArray(a) ? a.filter(item => item && typeof item === 'object') : []
export function normalize(raw) {
  if (!raw || !numeric(raw.ts) || raw.ts < 1 || raw.ts >= 1e11) throw Error('Invalid snapshot')
  return {
    ...raw, latest: raw.latest || {}, summary: raw.summary || {}, health: raw.health || {},
    history:list(raw.history).filter(x => numeric(x.ts)).sort((a,b) => a.ts - b.ts),
    services:list(raw.services), versions:raw.versions || {}, freshness:raw.freshness || {},
    events:list(raw.events), timers:list(raw.timers), maintenance:list(raw.maintenance),
    report:[...operationChecks(raw.operations,raw.ts), ...runtimeChecks(raw.resilience,raw.ts), ...list(raw.report).filter(r=>!['S04','S10','S11','S03','S05','S09'].includes(r.id))], speed:list(raw.speed).filter(x => numeric(x.ts)).sort((a,b) => a.ts - b.ts),
    errors:Array.isArray(raw.errors) ? raw.errors.length : 0
  }
}
export function poll({load, success, failure, delay=45000, timeout=15000}) {
  let enabled = false, running = null, next, queued = false
  async function refresh() {
    if (!enabled || running) return
    clearTimeout(next)
    running = new AbortController()
    const stop = setTimeout(() => running.abort('timeout'), timeout)
    try {
      const result = await load(running.signal)
      if (running.signal.aborted) throw Error('Cancelled')
      if (enabled) success(result)
    } catch {
      if (enabled && !queued) failure()
    } finally {
      clearTimeout(stop)
      running = null
      if (enabled) next = setTimeout(refresh, queued ? 0 : delay)
      queued = false
    }
  }
  return {
    refresh,
    visible(value) {
      if (enabled === value) return
      enabled = value
      clearTimeout(next)
      if (!value) running?.abort()
      else if (running) queued = true
      else refresh()
    }
  }
}

const guidance = {
  P4:'See Maintenance → Health checks for individual services.',
  P5:'Check the snapshot schedule and available storage.',
  R2:'Check pending updates before scheduling a restart.',
  R3:'Review the last shutdown in the local boot history.',
  R4:'Check failed services and their latest journal entries.',
  R5:'Check the boot recorder for missing startup timings.',
  R6:'Compare managed files with the approved configuration.',
  R7:'See System → Memory and disk for recent SD writes.',
  R8:'Check free space and recent disk growth before adding files.',
  R9:'Check the journal size settings on the Pi.',
  R10:'Check the build cache job and Docker availability.',
  R11:'Check the package cache schedule and APT activity.',
  R12:'Review restore verification and free space.',
  R13:'Inspect recent file growth in the local report.',
  R14:'Check free inodes and directories with many small files.',
  'R15/R16':'See Network → Observations for recent reachability patterns.',
  R19:'Compare recent speed tests with the historical baseline.',
  R23:'Review the latest local configuration audit.',
  R24:'Check the container timer and Docker availability.',
  R25:'Compare upstream image versions with pinned versions.',
  R26:'Review inactive builds before removing anything.',
  R27:'Check available development tool releases.',
  R28:'Check the reliability timer in Maintenance → Schedules.'
}
export function hint({id}) {
  return Object.hasOwn(guidance,id) ? guidance[id] : 'See Maintenance → Full report.'
}

// Learn the active release once. Ignore old deployments that have no release metadata.
export function releaseWatcher() {
  let current
  return release=>{
    if (typeof release!=='string' || !/^[a-f0-9]{64}$/.test(release)) return false
    const changed = !!current && release !== current
    current = release
    return changed
  }
}

export function staleReasons(data, now) {
  const stale = []
  if (!data) return stale
  if (now-data.ts>180 || data.ts-now>60) stale.push('Snapshot')
  if (!numeric(data.latest.ts) || now-data.latest.ts>180 || data.latest.ts-now>60) stale.push('Readings')
  if (!numeric(data.health.ts) || now-data.health.ts>900 || data.health.ts-now>60) stale.push('Device health')
  return stale
}
