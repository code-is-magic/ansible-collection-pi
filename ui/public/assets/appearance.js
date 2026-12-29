// Parser-blocking, after the stylesheet and before any visible markup.
;(() => {
  const key='demo-pi.appearance.v1'
  const media=matchMedia('(prefers-color-scheme: dark)')
  const root=document.documentElement
  const valid=value=>['day','night','contrast'].includes(value)?value:'system'
  let choice='system'
  try { choice=valid(localStorage.getItem(key)) }
  catch { console.warn('Appearance storage unavailable') }
  function apply() {
    const mode=choice==='system'?(media.matches?'night':'day'):choice
    root.dataset.theme=mode
    document.querySelector('meta[name="theme-color"]').content=getComputedStyle(root).getPropertyValue('--page').trim()
    const field=document.getElementById('appearance')
    if(!field) return
    field.value=choice
    field.title='Appearance · '+field.selectedOptions[0].textContent
    field.parentElement.dataset.mode=choice
  }
  apply()
  media.addEventListener('change',apply)
  addEventListener('storage',e=>{
    if(e.key!==key && e.key!==null) return
    choice=valid(e.newValue)
    apply()
  })
  document.addEventListener('DOMContentLoaded',()=>{
    apply()
    document.getElementById('appearance').addEventListener('change',event=>{
      choice=valid(event.target.value)
      apply()
      try { localStorage.setItem(key,choice) }
      catch { console.warn('Appearance choice applies to this tab only') }
    })
  })
})()
