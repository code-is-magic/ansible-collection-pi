import {guideLink} from './guide.js'

// Consequences are possible dependencies. Only observed failures enter the check counts.
const clusters=[
  [['docker.service'],'I9','Docker','Proxy, dashboard, speed tests and container statistics may be affected. SSH is independent of Docker. Check the Docker service first.'],
  [['ssh.service'],'I3','SSH','Shell access and VS Code Remote may be unavailable. Preserve existing sessions and check SSH locally.'],
  [['tailscaled.service','headscale'],'P6','Private network','Remote shell and dashboard access may fail. Check Tailscale from the local network before changing access settings.'],
  [['demo-edge.socket','demo-proxy.service'],'H15e','Web ingress','Dashboard, metrics and speed results may be unreachable. Inspect the edge socket and proxy.'],
  [['demo-ui-backend.socket','demo-ui-data.socket'],'I19','Dashboard','Pages or fresh readings may be unavailable. Check the dashboard sockets.'],
  [['S03','space','S10'],'S10','Storage','Snapshots and history depend on writes. Preserve access and check storage mode and the reserve before retrying jobs.'],
  [['S04'],'S04','History integrity','Charts or reports may be incomplete. Preserve the affected database before recovery.'],
  [['S11','power'],'S11','Power','Throttling and unreliable writes are possible. Inspect the power supply and cable.'],
  [['S05'],'S05','Clock','Check timestamp confidence before relying on schedules and incident timelines.'],
  [['S09','apt-daily-upgrade.timer'],'S09','Security updates','Check upgrade delivery evidence before assuming the device is current.'],
  [['snapshot','demo-snapshot.timer','P5','R12'],'P5','Local recovery','Review the last usable snapshot and restore check before relying on backups.']
]
export function impacts(data) {
  const faults=new Set(data.services.filter(s=>s.state==='failed'||s.state==='inactive').map(s=>s.name))
  for (const [key,value] of Object.entries(data.health.checks||{})) if(value===false) faults.add(key)
  for (const r of data.report) if(['failed','review','error'].includes(r.status)) faults.add(r.id)
  const cards=clusters.filter(([keys])=>keys.some(k=>faults.has(k))).map(([keys,id,title,action])=>
    `<p><b>${guideLink(id,title)}</b> · ${keys.filter(k=>faults.has(k)).join(', ')}<br>${action}</p>`)
  return cards.length?`<section class="panel impact"><div class="row"><h2>Possible impact</h2>${guideLink('F05','How it works')}</div>${cards.join('')}</section>`:''
}
