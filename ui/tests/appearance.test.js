import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'

const read=path=>readFileSync(new URL('../'+path,import.meta.url),'utf8')
const script=read('public/assets/appearance.js')
const css=read('appearance.css')
const luminance=hex=>hex.match(/../g).map(x=>parseInt(x,16)/255)
  .map(x=>x<=0.04045?x/12.92:((x+.055)/1.055)**2.4)
  .reduce((sum,x,i)=>sum+x*[.2126,.7152,.0722][i],0)
const ratio=(a,b)=>(Math.max(a,b)+.05)/(Math.min(a,b)+.05)
for(const mode of ['day','night','contrast']) {
  test(mode+' text, controls, graph labels and series meet contrast thresholds',()=>{
    const selector=mode==='day'?':root {':':root[data-theme='+mode+'] {'
    const palette=Object.fromEntries([...css.split(selector)[1].split('}')[0]
      .matchAll(/--([a-z-]+):#([0-9a-f]{6})/g)].map(([,key,hex])=>[key,luminance(hex)]))
    function check(fg,bg,min=4.5) {
      const actual=ratio(palette[fg],palette[bg])
      assert.ok(actual>=min,fg+' on '+bg+' is '+actual)
    }
    for(const bg of ['panel','page','soft']) {
      for(const fg of ['ink','sub','green','blue','warn']) check(fg,bg)
      check('trace',bg,3)
      check('focus',bg,3)
    }
    for(const [fg,bg] of [['green','good-bg'],['blue','learning-bg'],['bad','bad-bg'],
      ['warn','warn-bg'],['green','active'],['green','hover'],['on-green','green']]) check(fg,bg)
  })
}

function load(initial,blocked=false) {
  const events={}, root={dataset:{}}, meta={}
  const field={selectedOptions:[{textContent:'System'}],parentElement:{dataset:{}},
    addEventListener:(name,fn)=>events.select=fn}
  const media={matches:true,addEventListener:(name,fn)=>events.system=fn}
  const saved={getItem(){if(blocked)throw Error('blocked');return initial},
    setItem(k,v){if(blocked)throw Error('blocked');this[k]=v}}
  let ready=false
  runInNewContext(script,{
    console:{warn(){}},localStorage:saved,matchMedia:()=>media,addEventListener:(name,fn)=>events[name]=fn,
    getComputedStyle:()=>({getPropertyValue:()=>'#000000'}),
    document:{documentElement:root,querySelector:()=>meta,getElementById:()=>ready?field:null,
      addEventListener:(name,fn)=>events[name]=fn}
  })
  const initialTheme=root.dataset.theme
  ready=true
  events.DOMContentLoaded()
  return {initialTheme,field,media,events,saved,theme:()=>root.dataset.theme}
}
test('explicit choice applies before markup, tracks tab updates and resumes system on clear',()=>{
  const {initialTheme,field,media,events,saved,theme}=load('contrast')
  assert.equal(initialTheme,'contrast')
  events.select({target:{value:'day'}})
  assert.equal(saved['demo-pi.appearance.v1'],'day')
  events.system()
  assert.equal(theme(),'day')
  events.storage({key:'demo-pi.appearance.v1',newValue:'night'})
  assert.equal(field.value,'night')
  events.storage({key:null,newValue:null})
  assert.equal(field.value,'system')
  media.matches=false
  events.system()
  assert.equal(theme(),'day')
})
test('invalid choice or disabled storage falls back to system and allows tab-only selection',()=>{
  for(const blocked of [true,false]) {
    const {initialTheme,events,theme}=load('invalid',blocked)
    assert.equal(initialTheme,'night')
    events.select({target:{value:'contrast'}})
    assert.equal(theme(),'contrast')
  }
})
