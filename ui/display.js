import defaults from './display.json' with {type:'json'}

// Build-time display values only. No arbitrary inventory fields enter the bundle.
export function displayRenderer(source=defaults) {
  const {hostname,user,workspace,timezone}=source
  if(Object.keys(source).sort().join(',')!=='hostname,timezone,user,workspace' ||
      ![hostname,user,workspace,timezone].every(v=>typeof v==='string') ||
      !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(hostname) ||
      !/^[a-z_][a-z0-9_-]{0,31}$/.test(user) || user==='root' ||
      !workspace.startsWith('/home/'+user+'/') || !/^\/home\/[a-z0-9_-]+(?:\/[a-zA-Z0-9_][a-zA-Z0-9_.-]*)+$/.test(workspace) ||
      !/^[A-Za-z0-9_+-]+(?:\/[A-Za-z0-9_+-]+)*$/.test(timezone))
    throw Error('Invalid dashboard display settings')
  new Intl.DateTimeFormat('en',{timeZone:timezone})
  const values={hostname,user,workspace,timezone,city:timezone.split('/').at(-1).replaceAll('_',' ')}
  return text=>text.replace(/@@pi\.([a-z_]+)@@/g,(_,key)=>{
    if(!Object.hasOwn(values,key)) throw Error('Unexpected dashboard placeholder')
    return values[key]
  })
}
