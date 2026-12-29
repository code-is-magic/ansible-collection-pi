import {duration, fmt, numeric, time} from './data.js'

const palette = ['var(--trace)', 'var(--blue)']
const cursors = new Map()

export function grid(peak) {
  const base = 10 ** Math.floor(Math.log10(peak))
  const step = [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(n => n * base >= peak) || 10
  const count = [1.25,1.5,2.5,3,5,6,10].includes(step) ? 5 : 4
  return {ceiling:step*base,count}
}
export function coverage(points) {
  if (!points.length) return 'No readings'
  if (points.length===1) return 'One reading'
  return duration(points.at(-1).ts - points[0].ts)+' span'
}

const charts = new Map()
export function clearCharts() { charts.clear() }

export function chart(title, unit, rows, start, end, series, maxGap, fixedMax, gaps=[], hours=24, controls='', note='') {
  const id = 'plot' + charts.size
  const points = rows.filter(row => row.ts >= start && row.ts <= end)
    .map(row => ({ts:row.ts, count:row.count, gap:row.gap, expected:row.expected, values:series.map(([,read]) => read(row))}))
  const legend = series.map(([label],i) => {
    const n = points.at(-1)?.values[i]
    return `<span class="series s${i}">${label} <b>${fmt(n,2)}</b></span>`
  }).join('')
  const exists = points.some(p => p.values.some(numeric))
  if (exists) charts.set(id, {points, start, end, series, unit, maxGap, fixedMax, title, gaps})
  return `<section class="panel chart"><div class="row"><h2>${title} <small>${unit}</small></h2>${controls}</div>
    <div class="chart-meta"><div class="legend">${legend}</div>
    <small>${note || coverage(points)+' · '+hours+'h window'}</small></div>
    ${exists ? `<div class="plot" id="${id}" tabindex="0" role="slider" aria-label="${title} in ${unit}. Use arrows to inspect readings." aria-valuemin="1"
      aria-valuemax="${points.length}" aria-valuenow="${points.length}"></div>`
       : '<div class="empty plot">No valid readings in this window</div>'}</section>`
}

export function draw() {
  for (const [id, data] of charts) {
    const el = document.getElementById(id)
    if (!el) continue
    const {points, start, end, series, unit, maxGap, fixedMax, gaps, title} = data
    const w = el.clientWidth, h = el.clientHeight, left = 45, top = 10, right = w - 9, bottom = h - 30
    const peak = Math.max(0.1, ...points.flatMap(p => p.values.filter(numeric)))
    const {ceiling,count} = grid(fixedMax || peak)
    const x = ts => left + (ts - start)/(end - start) * (right-left)
    const y = value => bottom - value / ceiling * (bottom-top)
    const label = ts => end - start > 86400 ? time(ts,true).split(',')[0] : time(ts)
    let svg = ''
    const ticks = Math.min(6,Math.max(2,Math.floor((right-left)/67)))
    for (let i=0; i<=count; i++) {
      const n = ceiling * i/count
      svg += `<path d="M${left} ${y(n)}H${right}" stroke="var(--line)" stroke-dasharray="3 3"/>
        <text x="${left-8}" y="${y(n)+4}" text-anchor="end">${n>=1000?fmt(n/1000,2)+'k':fmt(n,ceiling<1?3:2)}</text>`
    }
    const step = [60,120,300,600,900,1200,1800,3600,7200,10800,14400,21600,28800,86400,172800,259200,432000,604800,1296000,2592000,3888000].find(s=>s>=(end-start)/(ticks+0.75))
    svg += `<text x="${left}" y="${h-5}">${label(start)}</text>
      <text x="${right}" y="${h-5}" text-anchor="end">${label(end)}</text>`
    for (let t=Math.ceil(start/step)*step; t<end; t+=step) {
      const tx = x(t)
      if (tx-left<60 || right-tx<60) continue
      svg += `<text x="${tx}" y="${h-5}" text-anchor="middle">${label(t)}</text>`
    }
    series.forEach((_,index) => {
      const color = palette[index]
      svg += `<defs><linearGradient id="${id}-${index}" x2="0" y2="1"><stop stop-color="${color}" stop-opacity=".16"/>
        <stop offset="1" stop-color="${color}" stop-opacity=".01"/></linearGradient></defs>`
      let segment = []
      function flush() {
        if (!segment.length) return
        const line = segment.map(({ts,values}) => x(ts).toFixed(1) + ',' + y(values[index]).toFixed(1)).join(' ')
        const last = segment.at(-1)
        if (segment.length > 1) {
          svg += `<path fill="url(#${id}-${index})" d="M${line} V${bottom} H${x(segment[0].ts)}Z"/>
            <polyline points="${line}" fill="none" stroke="${color}" stroke-width="2" stroke-dasharray="${index ? '5 2': 'none'}" stroke-linejoin="round"/>`
        }
        svg += `<circle cx="${x(last.ts)}" cy="${y(last.values[index])}" r="2.6" fill="${color}"/>`
        segment = []
      }
      for (const p of points) {
        const previous = segment.at(-1)?.ts
        const interrupted = gaps.some(g=>previous < g.end && p.ts > g.start)
        if (!numeric(p.values[index]) || p.ts - previous > maxGap || interrupted) flush()
        if (numeric(p.values[index])) segment.push(p)
      }
      flush()
    })
    el.innerHTML = `<svg aria-hidden="true" width="${w}" height="${h}">${svg}</svg><div class="cursor" hidden></div><div class="tip" hidden></div>`
    const tip = el.querySelector('.tip'), cursor = el.querySelector('.cursor')
    let current = points.length - 1
    function select(i, show = true) {
      current = Math.max(0, Math.min(points.length - 1, i))
      const p = points[current], px = x(p.ts)
      const text = [time(p.ts,true), ...series.map(([key],k) => key + '  ' + fmt(p.values[k], 2) + ' ' + unit)]
      if (numeric(p.count)) text.push(p.count ? p.count+' of ~'+p.expected+' samples'+(p.gap?' · Gap':''):'Missing interval')
      el.setAttribute('aria-valuenow', current+1)
      el.setAttribute('aria-valuetext', text.join(', '))
      tip.textContent = text.join('\n')
      tip.hidden = cursor.hidden = !show
      cursor.style.left = px + 'px'
      tip.style.left = Math.max(0, px + 12 + tip.offsetWidth > w ? px - tip.offsetWidth - 12 : px + 12) + 'px'
    }
    if (cursors.has(title)) {
      const desired=cursors.get(title)
      current=points.reduce((best,p,i)=>Math.abs(p.ts-desired)<Math.abs(points[best].ts-desired)?i:best,0)
    }
    select(current, document.activeElement===el)
    el.onpointermove = el.onpointerdown = event => {
      const px = event.clientX - el.getBoundingClientRect().left
      select(points.reduce((best, p, i) => Math.abs(x(p.ts)-px) < Math.abs(x(points[best].ts)-px) ? i : best, 0))
    }
    el.onpointerleave = el.onblur = () => {tip.hidden = cursor.hidden = true; cursors.delete(title)}
    el.onfocus = () => select(current)
    el.onkeydown = event => {
      if (event.key==='Escape') {el.onblur(); return}
      const actions = {ArrowLeft:current-1, ArrowDown:current-1, ArrowRight:current+1, ArrowUp:current+1, Home:0, End:points.length-1}
      if (Object.hasOwn(actions,event.key)) {
        event.preventDefault()
        select(actions[event.key])
        cursors.set(title, points[current].ts)
      }
    }
  }
}
